"""凭证轮换的 Celery 入口。

这里只做三件事：注册任务、转发参数、记一行结果日志。
业务逻辑全在 service 里，视图与管理命令也调 service，不调本模块。

任务名保持 `ops_instance_credential.task.*`：
settings 的 CELERY_BEAT_SCHEDULE 与 CELERY_TASK_ROUTES 都按这个路径匹配，
改文件名会让已部署环境的 beat 找不到任务。

celery 未安装时自动退化为普通函数，.delay() 等同同步调用，便于本地直接验证。
"""

import logging

from ops_instance_credential.service import (
    audit_rotation_coverage,
    discard_expired_old_passwords,
    expire_pending_rotations,
    recover_stuck_rotations,
    run_due_rotation,
)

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
def scheduled_password_rotation(operator="celery-beat"):
    """Celery beat 定时入口（每分钟扫描）。周期与错峰都由 service 层决定。"""
    return run_due_rotation(operator=operator)


@shared_task
def scheduled_discard_old_passwords():
    """旧口令保留期到期后回收（DISCARD OLD PASSWORD）。"""
    return discard_expired_old_passwords()


@shared_task
def scheduled_expire_pending_rotations():
    """Celery beat 定时入口：超时待确认轮换收尾，顺带巡检卡死的 ROTATING 凭证。"""
    stuck = recover_stuck_rotations()
    result = expire_pending_rotations()
    if stuck["recovered"]:
        logger.warning("巡检复位卡死凭证 %d 条", stuck["recovered"])
    result["recovered"] = stuck["recovered"]
    return result


@shared_task
def scheduled_rotation_coverage_audit():
    """每日巡检：实例没有可自动轮换的凭证、凭证绑定到已删除实例。

    缺口只写 ERROR 日志，由容器日志 / 日志采集器告警；返回摘要便于手动触发时查看。
    """
    result = audit_rotation_coverage()
    logger.info(
        "轮换覆盖巡检：实例 %s，未覆盖 %s，孤立凭证 %s",
        result["checked_instances"],
        result["uncovered_instances"],
        result["orphan_credentials"],
    )
    return result
