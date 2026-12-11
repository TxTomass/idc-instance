"""审计写入与统一的失败收尾。

旧实现里 `_mark_failed` 与 `expire_pending_rotations` 各写了一套失败收尾，
后者已经漂移（不累加 retry_count、状态直接写 SWITCH_TIMEOUT）。
现在只有 fail() 一条路径，调用方只决定「回滚方式」和「最终状态」。
"""

import logging

from django.utils import timezone

from common.models.bussiness_models import (
    AccessResult,
    AccessType,
    RotateLogStatus,
    RotateStatus,
)
from ops_instance_credential.service.policy import retry_delay
from ops_instance_credential.service.remote import get_backend
from ops_instance_credential.service.state_machine import transition
from ops_secret_access_log.models import SecretAccessLogModel

logger = logging.getLogger(__name__)


def record_audit(credential, operator, result, detail, client_ip=None):
    """审计写入失败不能让轮换主流程回滚，但必须留 ERROR 日志。"""
    if credential is None:
        return
    try:
        SecretAccessLogModel.objects.create(
            credential=credential,
            accessor=(operator or "system")[:64],
            access_type=AccessType.ROTATE,
            client_ip=client_ip,
            result=result,
            deny_reason=(detail or "")[:128],
        )
    except Exception:
        logger.exception("轮换审计写入失败 credential=%s", credential.pk)


def rollback_remote(instance, db_username, shadow_username=None, restore_old=False, old_plain=""):
    """远端回滚，返回 (是否成功, 说明文字)。

    单独暴露是因为调用方必须在事务外执行：它要走网络，
    不能把行锁和连接一起压在长事务里。
    """
    if not (shadow_username or restore_old) or instance is None:
        return True, ""
    try:
        backend = get_backend(instance)
        if shadow_username:
            ok = backend.drop_shadow(shadow_username)
            return ok, "影子账号已清理" if ok else "影子账号清理失败"
        backend.restore(db_username, old_plain)
        return True, "旧口令已恢复"
    except Exception as exc:
        logger.exception("凭证 %s 轮换回滚失败", db_username)
        return False, f"回滚失败：{exc}"


def fail_rotation(
    *,
    credential,
    log,
    message,
    operator="",
    client_ip=None,
    shadow_username=None,
    restore_old=False,
    old_plain="",
    final_status=None,
    bump_retry=True,
    rollback_result=None,
    now=None,
):
    """统一失败收尾：回滚远端 → 记日志 → 落库 → 排下次重试 → 审计。

    rollback_result 由调用方在事务外先做完回滚再传进来；
    不传则就地执行（仅适用于调用方本来就没有事务的场景）。
    返回与用例层一致的 (False, log, message)。
    """
    now = now or timezone.now()
    if rollback_result is None:
        rollback_result = rollback_remote(
            credential.instance, credential.db_username,
            shadow_username, restore_old, old_plain,
        )
    rollback_ok, detail = rollback_result

    retry_count = (log.retry_count or 0) + 1 if bump_retry else (log.retry_count or 0)
    error_msg = (
        f"{message or '轮换失败'}；{detail}" if detail else str(message or "轮换失败")
    )[:512]
    status = final_status or (
        RotateLogStatus.ROLLBACK if rollback_ok and detail else RotateLogStatus.DB_FAILED
    )

    fields = {
        "error_msg": error_msg,
        "retry_count": retry_count,
        "finished_at": now,
    }
    if shadow_username or restore_old:
        fields.update(
            rollback_at=now,
            rollback_by=(operator or "system")[:32],
            rollback_reason=detail[:255],
        )
    transition(log, status, **fields)

    credential.rotate_status = RotateStatus.FAILED
    credential.next_rotate_at = now + retry_delay(retry_count)
    credential.save(update_fields=["rotate_status", "next_rotate_at", "updated_at"])
    record_audit(credential, operator, AccessResult.ERROR, f"轮换失败：{error_msg}"[:128], client_ip)
    return False, log, error_msg
