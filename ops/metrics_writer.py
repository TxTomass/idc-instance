import logging
import queue
import socket
import threading
import time
from urllib.parse import urlsplit

from django.conf import settings

logger = logging.getLogger(__name__)

BATCH_SIZE = 200         # 每批最多投递条数：与任务端 BULK_CHUNK 对齐，一批基本一次 INSERT
FLUSH_INTERVAL = 2.0     # 最长攒批时间（秒）
QUEUE_MAXSIZE = 5000     # 队列上限，超出即丢弃，避免内存膨胀
BROKER_BACKOFF = 60.0    # broker 不可达后的熔断时长（秒）
BROKER_PROBE_TIMEOUT = 0.3  # broker 探活超时（秒）

_queue = queue.Queue(maxsize=QUEUE_MAXSIZE)
_worker_lock = threading.Lock()
_worker_started = False
_broker_retry_after = 0.0


def enqueue(metric):
    """把一条指标放入待投递队列（非阻塞）。"""
    _ensure_worker()
    try:
        _queue.put_nowait(metric)
    except queue.Full:
        logger.warning("耗时指标队列已满（%d），丢弃一条指标", QUEUE_MAXSIZE)


def flush_now():
    """把队列中剩余指标立刻投递，返回排空条数。"""
    drained = []
    while True:
        try:
            drained.append(_queue.get_nowait())
        except queue.Empty:
            break
    if drained:
        _flush(drained)
    return len(drained)


def _ensure_worker():
    global _worker_started
    if _worker_started:
        return
    with _worker_lock:
        if _worker_started:
            return
        threading.Thread(target=_loop, name="metrics-writer", daemon=True).start()
        _worker_started = True


def _loop():
    while True:
        batch = _take_batch()
        if batch:
            _flush(batch)


def _take_batch():
    """攒够 BATCH_SIZE 条或等满 FLUSH_INTERVAL 秒，就返回一批。"""
    batch = []
    deadline = time.monotonic() + FLUSH_INTERVAL
    while len(batch) < BATCH_SIZE:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        try:
            batch.append(_queue.get(timeout=min(remaining, 0.5)))
        except queue.Empty:
            continue
    return batch


def _flush(rows):
    """整批交给 Celery；投递失败只记错误日志，不再本地兜底入库。"""
    _publish_via_celery(rows)


def _broker_reachable():
    """
        毫秒级 TCP 探活，判断 broker 是否在线。
        不直接靠 `delay()` 抛异常判断：broker 不可达时 celery 会先卡在 kombu 重连上
    （   实测约 64 秒才返回），后台写线程会被整段堵死。先花 0.3 秒探端口代价更小。
    """
    url = getattr(settings, "CELERY_BROKER_URL", "") or ""
    parts = urlsplit(url)
    host = parts.hostname or "127.0.0.1"
    port = parts.port or (6380 if parts.scheme == "rediss" else 6379)
    try:
        with socket.create_connection((host, port), timeout=BROKER_PROBE_TIMEOUT):
            return True
    except OSError:
        return False


def _publish_via_celery(rows):
    """在后台线程里投递；任何失败都记错误日志并进入熔断窗口，指标丢弃。"""
    global _broker_retry_after
    now = time.monotonic()

    if now < _broker_retry_after:
        logger.error(
            "耗时指标投递失败：Celery broker 处于熔断窗口（剩余 %.0fs），丢弃 %d 条",
            _broker_retry_after - now,
            len(rows),
        )
        return

    if not _broker_reachable():
        _broker_retry_after = now + BROKER_BACKOFF
        logger.error(
            "耗时指标投递失败：Celery broker 不可达（%s），丢弃 %d 条，%.0fs 内不再重试",
            getattr(settings, "CELERY_BROKER_URL", ""),
            len(rows),
            BROKER_BACKOFF,
        )
        return

    try:
        from ops.celery import record_api_metrics
    except Exception as exc:  # Celery 未安装 / 导入失败
        _broker_retry_after = now + BROKER_BACKOFF
        logger.error(
            "耗时指标投递失败：Celery 任务不可用，丢弃 %d 条：%s", len(rows), exc
        )
        return

    try:
        # 整批一次投递：任务端做 bulk_create，一批只占一条数据库连接
        record_api_metrics.delay(rows)
    except Exception as exc:
        _broker_retry_after = now + BROKER_BACKOFF
        logger.error(
            "耗时指标投递失败：broker/Redis 写入异常，丢弃 %d 条：%s", len(rows), exc
        )
