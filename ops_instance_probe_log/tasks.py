import asyncio
import os
from datetime import timedelta

from django.utils import timezone

from ops_db_instance.models import OpsDbInstanceModel
from ops_instance_probe_log.models import OpsInstanceProbeLogModel
from ops_instance_probe_log.service import DEFAULT_TIMEOUT, batch_check_targets

try:
    from celery import shared_task
except ImportError:  # Celery 未安装时退化为普通函数

    def shared_task(*args, **kwargs):
        def _decorator(func):
            func.delay = func
            return func

        return _decorator


# 探测记录是「高频小数据」， 过期清理
RETENTION_DAYS = int(os.getenv("PROBE_LOG_RETENTION_DAYS", "30"))


def _probe_all(timeout=DEFAULT_TIMEOUT):
    instances = list(
        OpsDbInstanceModel.objects.filter(is_deleted=False).exclude(host="")
    )
    if not instances:
        return {"total": 0, "reachable": 0, "unreachable": 0, "skipped": True}

    results = asyncio.run(
        batch_check_targets(
            [(inst.host, inst.port) for inst in instances], timeout=timeout
        )
    )

    now = timezone.now()
    logs = []
    for inst, res in zip(instances, results):
        logs.append(
            OpsInstanceProbeLogModel(
                instance=inst,
                probe_time=now,
                is_reachable=res["is_reachable"],
                latency_ms=res.get("latency_ms"),
                error_code=res.get("error_code", ""),
                error_msg=(res.get("error_msg") or "")[:255],
            )
        )
        # 回写实例的实时状态，前端列表页直接读这几个字段，不必每次翻日志表
        inst.last_probe_at = now
        inst.last_probe_result = res["is_reachable"]
        inst.status = res["status"]
        inst.updated_at = now

    OpsInstanceProbeLogModel.objects.bulk_create(logs, batch_size=200)
    OpsDbInstanceModel.objects.bulk_update(
        instances,
        ["last_probe_at", "last_probe_result", "status", "updated_at"],
        batch_size=200,
    )

    reachable = sum(1 for r in results if r["is_reachable"])
    return {
        "total": len(instances),
        "reachable": reachable,
        "unreachable": len(instances) - reachable,
        "skipped": False,
    }


@shared_task
def probe_all_instances(timeout=DEFAULT_TIMEOUT):
    """周期性探测全部实例，写探测明细并回写实例状态。"""
    summary = _probe_all(timeout=timeout)

    if not summary.get("skipped"):
        cutoff = timezone.now() - timedelta(days=RETENTION_DAYS)
        deleted, _ = OpsInstanceProbeLogModel.objects.filter(
            probe_time__lt=cutoff
        ).delete()
        if deleted:
            summary["purged"] = deleted

    return summary
