"""单凭证轮换用例：编排 A/B/C 三段。

旧实现是一个 atomic 从头包到尾，中间夹着最长 5 秒的远端连接超时，
行锁与数据库连接被一起拖住；远端失败还得靠 DB 回滚「撤账」。

现在：
  A 段 rotation_prepare（短事务）锁行、校验、建 PENDING 日志、置 ROTATING；
  B 段 rotation_execute（无事务）健康检查 + 远端改密，纯网络 I/O；
  C 段 rotation_finalize（短事务）按结果写状态、凭证字段与审计。

批量路径（run_due_rotation）额外叠两层保护：
  - 哈希错峰：只处理「归属槽 == 当前槽」的凭证，把到期洪峰摊到窗口内；
  - 分布式信号量：跨 worker 限制同时改密的执行体数量。
"""

import logging

from django.utils import timezone

from common.models.bussiness_models import RotateLogStatus, RotateStatus, TriggerType
from ops_instance_credential.models import OpsInstanceCredentialModel
from ops_instance_credential.service.policy import (
    defer_until,
    due_queryset,
    get_policy,
    slot_now,
)
from ops_instance_credential.service.remote_semaphore import RemoteSemaphore
from ops_instance_credential.service.rotation_execute import Outcome, execute
from ops_instance_credential.service.rotation_finalize import (  # noqa: F401
    apply_new_password,
    finalize,
)
from ops_instance_credential.service.rotation_prepare import prepare
from ops_password_rotate_log.models import OpsPasswordRotateLogModel

logger = logging.getLogger(__name__)

__all__ = ["apply_new_password", "recover_stuck_rotations", "rotate_one", "run_due_rotation"]


def rotate_one(credential, trigger_type=TriggerType.CRON, operator="", force=False, client_ip=None):
    """对单个凭证执行一次轮换。返回 (ok, log, message)。"""
    attempt, error = prepare(credential, trigger_type, operator, force)
    if error:
        return False, None, error

    try:
        outcome = execute(attempt)
    except Exception as exc:  # 兜底：B 段的意外不能把凭证留在 ROTATING
        logger.exception("凭证 %s 执行段异常", attempt.credential_id)
        outcome = Outcome(error=exc, need_restore=False)

    try:
        return finalize(attempt, outcome, operator, client_ip)
    except Exception as exc:
        logger.exception("凭证 %s 收尾段异常，尝试复位", attempt.credential_id)
        _recover(attempt, f"收尾阶段异常：{exc}")
        return False, None, f"收尾失败：{exc}"


def _recover(attempt, reason):
    """兜底复位：绕过状态机直接改，宁可留痕也不要让凭证永远卡在 ROTATING。"""
    now = timezone.now()
    try:
        OpsInstanceCredentialModel.objects.filter(
            pk=attempt.credential_id, rotate_status=RotateStatus.ROTATING
        ).update(rotate_status=RotateStatus.FAILED, next_rotate_at=defer_until(now))
        OpsPasswordRotateLogModel.objects.filter(
            pk=attempt.log_id, status=RotateLogStatus.PENDING
        ).update(
            status=RotateLogStatus.DB_FAILED,
            error_msg=(reason or "执行中断")[:512],
            finished_at=now,
        )
    except Exception:
        logger.exception("凭证 %s 兜底复位失败，需人工检查", attempt.credential_id)


def recover_stuck_rotations(now=None):
    """巡检：凭证停在 ROTATING、但最新日志不是「待确认」状态，说明执行体已经没了。

    这类凭证会被 due_queryset 与 prepare 双双拒绝，不修就永久卡住。
    """
    now = now or timezone.now()
    recovered = 0
    pending_statuses = {RotateLogStatus.PENDING, RotateLogStatus.SKIPPED}
    stuck = OpsInstanceCredentialModel.objects.filter(rotate_status=RotateStatus.ROTATING)
    for credential in stuck.iterator():
        log = (
            OpsPasswordRotateLogModel.objects.filter(credential=credential)
            .order_by("-id")
            .first()
        )
        if log is not None and log.status not in pending_statuses:
            # 有明确的待确认日志：属于正常流程，交给 expire 收尾
            continue
        credential.rotate_status = RotateStatus.FAILED
        credential.next_rotate_at = defer_until(now)
        credential.save(update_fields=["rotate_status", "next_rotate_at", "updated_at"])
        if log is not None and log.status == RotateLogStatus.PENDING:
            log.status = RotateLogStatus.DB_FAILED
            log.error_msg = "执行体中断，凭证卡在 ROTATING，已由巡检复位"[:512]
            log.finished_at = now
            log.save(update_fields=["status", "error_msg", "finished_at"])
        recovered += 1
        logger.warning("巡检复位卡死凭证 %s（log %s）", credential.pk, log.pk if log else None)
    return {"recovered": recovered}


def run_due_rotation(operator="celery-beat"):
    """扫描到期凭证并逐个轮换，返回统计结果。

    错峰：只在当前槽位处理对应凭证，1000 个同时到期会被摊到 jitter 窗口内。
    并发：每条轮换前先抢分布式信号量的名额，抢不到就顺延到下一轮。
    """
    policy = get_policy()
    now = timezone.now()
    slot = slot_now(now, policy)
    semaphore = RemoteSemaphore(policy.max_concurrent, policy.semaphore_ttl)

    ok_count, fail_count, skipped, deferred = 0, 0, 0, 0
    for credential in due_queryset(now, only_slot=slot, policy=policy):
        if credential.instance_id is None:
            skipped += 1
            continue

        token = semaphore.acquire(wait=policy.semaphore_wait)
        if token is None:
            deferred += 1
            continue
        try:
            ok, log, message = rotate_one(
                credential, trigger_type=TriggerType.CRON, operator=operator
            )
        finally:
            semaphore.release(token)

        if ok:
            ok_count += 1
        elif log is None:
            skipped += 1
        else:
            fail_count += 1
            logger.warning("凭证 %s 轮换未完成：%s", credential.pk, message)

    logger.info(
        "密码轮换结束：成功 %d，失败 %d，跳过 %d，让位 %d（槽位 %s）",
        ok_count, fail_count, skipped, deferred, slot,
    )
    return {"ok": ok_count, "failed": fail_count, "skipped": skipped, "deferred": deferred}
