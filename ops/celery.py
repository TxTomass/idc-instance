import logging

from celery import shared_task
from django.db import transaction

from ops_request_cost_log.models import OpsRequestCostLogModel

logger = logging.getLogger(__name__)

# 单次 bulk_create 的行数上限：兼顾 MySQL max_allowed_packet 与单条 SQL 的执行时间
BULK_CHUNK = 200

# 模型真实字段白名单：中间件多塞一个键不该毒死整批，过滤掉并告警即可
_MODEL_FIELDS = frozenset(
    field.name
    for field in OpsRequestCostLogModel._meta.concrete_fields
    if not field.auto_created
)


def _normalize(rows):
    if not rows:
        return []
    if isinstance(rows, dict):
        rows = [rows]

    cleaned = []
    unknown = set()
    for row in rows:
        if not isinstance(row, dict):
            logger.error("耗时指标入库：忽略非字典入参 %r", type(row).__name__)
            continue
        item = {}
        for key, value in row.items():
            if key in _MODEL_FIELDS:
                item[key] = value
            else:
                unknown.add(key)
        if item.get("request") and item.get("cost_bucket"):
            cleaned.append(item)
        else:
            logger.error("耗时指标入库：丢弃缺少 request/cost_bucket 的记录 %r", item)
    if unknown:
        logger.warning("耗时指标入库：忽略模型不存在的字段 %s", sorted(unknown))
    return cleaned


def _dedupe(rows):
    """批内按 request 去重（request 有唯一约束），避免自己把自己顶成 IntegrityError。"""
    seen = set()
    unique = []
    for row in rows:
        key = row["request"]
        if key in seen:
            continue
        seen.add(key)
        unique.append(row)
    return unique


def _bulk_insert(rows):
    """按块批量写入，返回提交给数据库的行数。
    `ignore_conflicts=True` ：任务带 acks_late，worker 若在写库成功后崩掉，broker 会重投同一批指标，靠 request 唯一约束幂等跳过，而不是整批报错重试三次后丢弃。
    """
    submitted = 0
    for start in range(0, len(rows), BULK_CHUNK):
        chunk = rows[start:start + BULK_CHUNK]
        objs = [OpsRequestCostLogModel(**row) for row in chunk]
        with transaction.atomic():
            OpsRequestCostLogModel.objects.bulk_create(objs, ignore_conflicts=True)
        submitted += len(objs)
    return submitted


@shared_task(bind=True, max_retries=3, default_retry_delay=5, acks_late=True)
def record_api_metrics(self, rows):
    """
        异步批量写入接口耗时指标。
            入参 rows 为指标字典列表（也兼容单条 dict），字段与 OpsRequestCostLogModel 一一对应
            （request 唯一标识、cost_bucket 必填）。整批一次 bulk_create，一条任务只占一条连接。
    """
    batch = _dedupe(_normalize(rows))
    if not batch:
        return {"received": 0, "written": 0}

    try:
        written = _bulk_insert(batch)
    except Exception as exc:
        # 连接中断等瞬时故障：整批重试；request 唯一约束 + ignore_conflicts 保证重试幂等
        logger.error("耗时指标入库失败，%d 条待重试：%s", len(batch), exc)
        raise self.retry(exc=exc)

    logger.info("耗时指标批量入库 %d 条（一次任务 / %d 个 SQL 块）",
                written, (written + BULK_CHUNK - 1) // BULK_CHUNK)
    return {"received": len(batch), "written": written}
