"""跨 worker 的分布式信号量：限住「同时连目标库改密」的执行体数量。

为什么不用 Celery 的 rate_limit / worker_concurrency：
- rate_limit 是「每分钟任务数」，不是「同时进行的数量」，慢连时会堆积；
- worker_concurrency 是单进程并发，多 worker / 多容器时上限会翻倍。

这里用 Redis ZSET 做计数：成员是 token，score 是过期时刻。
- acquire 前先清掉已过期的 token（进程被 kill 不还名额时靠它自愈）；
- 计数小于上限才写入，全程 Lua 保证原子；
- Redis 不可用时降级为进程内信号量，并只告警一次，不阻断轮换。
"""

import logging
import threading
import time
import uuid

from django.conf import settings

logger = logging.getLogger(__name__)

KEY = "ops:rotate:remote:sem"

# 清理过期 token + 名额判断 + 占位，三步必须原子
_ACQUIRE_LUA = """
local key = KEYS[1]
local token = ARGV[1]
local limit = tonumber(ARGV[2])
local ttl = tonumber(ARGV[3])
local now = tonumber(ARGV[4])
redis.call('ZREMRANGEBYSCORE', key, 0, now)
if redis.call('ZCARD', key) < limit then
  redis.call('ZADD', key, now + ttl * 1000, token)
  redis.call('PEXPIRE', key, ttl * 1000)
  return 1
end
return 0
"""

_RELEASE_LUA = """
redis.call('ZREM', KEYS[1], ARGV[1])
return 1
"""

_client = None
_client_broken = False
_local = None
_local_guard = threading.Lock()


def _redis_client():
    """模块级单例：信号量本身不该成为新的连接开销。"""
    global _client, _client_broken
    if _client is not None or _client_broken:
        return _client
    with _local_guard:
        if _client is not None or _client_broken:
            return _client
        try:
            import redis

            url = getattr(settings, "CELERY_BROKER_URL", "redis://127.0.0.1:6379/0")
            _client = redis.Redis.from_url(
                url, socket_connect_timeout=2, socket_timeout=2, decode_responses=True
            )
        except Exception as exc:
            _client_broken = True
            logger.warning("轮换信号量：Redis 不可用（%s），降级为进程内信号量", exc)
        return _client


def _fallback(limit):
    """进程内兜底：多进程时上限会放大，但至少不是无限。"""
    global _local
    with _local_guard:
        if _local is None or getattr(_local, "_limit", None) != limit:
            _local = threading.BoundedSemaphore(limit)
            _local._limit = limit
        return _local


class RemoteSemaphore:
    """with RemoteSemaphore(limit, ttl).hold() as ok: ..."""

    def __init__(self, limit=None, ttl=None, key=KEY):
        self.limit = int(limit if limit is not None else getattr(
            settings, "ROTATE_MAX_CONCURRENT", 10))
        self.ttl = int(ttl if ttl is not None else getattr(
            settings, "ROTATE_SEMAPHORE_TTL", 300))
        self.key = key

    def acquire(self, wait=0):
        """拿到名额返回 token，否则返回 None。wait>0 时轮询等待。"""
        if self.limit <= 0:
            return ""
        deadline = time.time() + max(0, wait)
        while True:
            token = self._try_acquire()
            if token is not None:
                return token
            if time.time() >= deadline:
                return None
            time.sleep(0.2)

    def _try_acquire(self):
        token = uuid.uuid4().hex
        client = _redis_client()
        if client is None:
            local = _fallback(self.limit)
            return "local:" + token if local.acquire(blocking=False) else None
        try:
            ok = client.eval(
                _ACQUIRE_LUA, 1, self.key, token,
                self.limit, self.ttl, int(time.time() * 1000),
            )
        except Exception as exc:
            logger.warning("轮换信号量：acquire 异常（%s），本轮降级放行", exc)
            return "degraded:" + token
        return token if int(ok) == 1 else None

    def release(self, token):
        """归还名额。任何异常都只记日志：不能因为还名额失败影响轮换结论。"""
        if not token:
            return
        if token.startswith("local:"):
            try:
                _fallback(self.limit).release()
            except Exception:
                pass
            return
        if token.startswith("degraded:"):
            return
        client = _redis_client()
        if client is None:
            return
        try:
            client.eval(_RELEASE_LUA, 1, self.key, token)
        except Exception as exc:
            logger.warning("轮换信号量：release 异常（%s），靠 TTL 自动回收", exc)

    def hold(self, wait=0):
        return _Hold(self, wait)

    def in_use(self):
        """当前占用数，诊断/测试用。"""
        client = _redis_client()
        if client is None:
            return None
        try:
            client.zremrangebyscore(self.key, 0, int(time.time() * 1000))
            return client.zcard(self.key)
        except Exception:
            return None


class _Hold:
    def __init__(self, semaphore, wait):
        self.semaphore = semaphore
        self.wait = wait
        self.token = None

    def __enter__(self):
        self.token = self.semaphore.acquire(self.wait)
        return self.token is not None

    def __exit__(self, *exc):
        self.semaphore.release(self.token)
        return False
