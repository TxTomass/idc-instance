import logging

from ops_daily_instance_stat.service import run_daily_instance_stat

try:
    from celery import shared_task
except ImportError:  # Celery 未安装时退化为普通函数

    def shared_task(*args, **kwargs):
        def _decorator(func):
            func.delay = func
            return func

        return _decorator

logger = logging.getLogger(__name__)


@shared_task
def aggregate_daily_instance_stat(stat_date=None):
    """按部门、集群两个维度统计指定日期（缺省昨天）的实例数量。零点定时落在这里。"""
    result = run_daily_instance_stat(stat_date)
    logger.info(
        "每日实例数量统计完成：date=%s total=%s 部门行=%s 集群行=%s",
        result["stat_date"], result["instance_total"],
        result["department_rows"], result["cluster_rows"],
    )
    return result
