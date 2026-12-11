"""轮换 C 段：按结果写库。

事务只包住校验与几次 UPDATE。失败路径的回滚是远端动作，必须在进入事务之前做完；
配置中心推送是 HTTP 往返，放在事务提交之后。

四条出口：
- skipped：目标库负载超阈值，写 skipped 日志、凭证回 idle、延后到下个时段（不算失败）；
- error：回滚远端 → fail_rotation 统一收尾；
- shadow：影子账号已建，本地仍用旧口令，等 confirm 再切换；
- dual：改密成功，旧口令保留 RETAIN_HOURS 后由定时任务回收。
"""

import logging
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from common.models.bussiness_models import (
    AccessResult,
    RotateLogStatus,
    RotateStatus,
)
from ops_db_instance.models import OpsDbInstanceModel
from ops_instance_credential.models import OpsInstanceCredentialModel
from ops_instance_credential.service.audit import (
    fail_rotation,
    record_audit,
    rollback_remote,
)
from ops_instance_credential.service.crypto import current_key_version, sha256_hex
from ops_instance_credential.service.notify import push_rotated_credential
from ops_instance_credential.service.policy import defer_until, get_policy, next_slot
from ops_instance_credential.service.state_machine import transition
from ops_password_rotate_log.models import OpsPasswordRotateLogModel

logger = logging.getLogger(__name__)


def apply_new_password(credential, *, new_enc, now, cycle, status):
    """把新口令落到本地凭证：密码、版本、计数、下次轮换时间。"""
    credential.password_enc = new_enc
    credential.key_version = current_key_version()
    credential.last_rotate_at = now
    credential.rotate_count = (credential.rotate_count or 0) + 1
    credential.next_rotate_at = next_slot(credential, now, cycle)
    credential.rotate_status = status
    credential.save(
        update_fields=[
            "password_enc", "key_version", "last_rotate_at",
            "rotate_count", "next_rotate_at", "rotate_status", "updated_at",
        ]
    )


def _rollback(attempt, outcome):
    """失败时的远端回滚，在事务外执行。"""
    instance = OpsDbInstanceModel.objects.filter(pk=attempt.instance_id).first()
    return rollback_remote(
        instance,
        attempt.db_username,
        outcome.shadow_username or None,
        outcome.need_restore,
        attempt.old_plain,
    )


def finalize(attempt, outcome, operator, client_ip):
    """按 B 段结果落库。返回 (ok, log, message)。"""
    if outcome.skipped:
        return _skip(attempt, outcome, operator, client_ip)

    rollback_result = _rollback(attempt, outcome) if outcome.error is not None else None
    now = timezone.now()
    push = None
    message = ""

    with transaction.atomic():
        credential = OpsInstanceCredentialModel.objects.get(pk=attempt.credential_id)
        log = OpsPasswordRotateLogModel.objects.get(pk=attempt.log_id)

        if outcome.error is not None:
            return fail_rotation(
                credential=credential,
                log=log,
                message=str(outcome.error),
                operator=operator,
                client_ip=client_ip,
                shadow_username=outcome.shadow_username or None,
                restore_old=outcome.need_restore,
                old_plain=attempt.old_plain,
                rollback_result=rollback_result,
                now=now,
            )

        new_password_fields = {
            "shadow_username": "",
            "new_password_enc": attempt.new_enc,
            "new_password_hash": sha256_hex(attempt.new_plain),
        }

        if outcome.kind == "shadow":
            transition(
                log,
                RotateLogStatus.SHADOW_ACCOUNT_CREATED,
                shadow_username=outcome.shadow_username,
                new_password_enc=attempt.new_enc,
                new_password_hash=sha256_hex(attempt.new_plain),
            )
            # 本地仍是旧账号/旧口令，等 confirm_app_switched 再切换；
            # ROTATING 同时阻止 beat 与手动重复触发。推送也留到确认之后。
            message = "影子账号已创建，等待应用切换确认"
            record_audit(credential, operator, AccessResult.SUCCESS, message, client_ip)
            return True, log, message

        wait_confirm = outcome.dual_supported and get_policy().wait_dual_confirm
        if wait_confirm:
            transition(log, RotateLogStatus.DUAL_PASSWORD_SET, **new_password_fields)
            apply_new_password(
                credential, new_enc=attempt.new_enc, now=now,
                cycle=attempt.cycle_hours, status=RotateStatus.ROTATING,
            )
            message = "已改密（双密码），等待应用切换确认"
            push = (credential.pk, log.pk)
        else:
            if outcome.dual_supported:
                # 保留「曾设置双密码」的中间态，与状态机转移表一致
                transition(log, RotateLogStatus.DUAL_PASSWORD_SET, **new_password_fields)
            transition(
                log, RotateLogStatus.COMMITTED, finished_at=now,
                **(new_password_fields if not outcome.dual_supported else {}),
            )
            # 旧口令不立刻丢弃：留出应用热更新的窗口，到期由定时任务回收
            if outcome.dual_supported:
                retain = max(0, get_policy().dual_retain_hours)
                if retain:
                    log.old_password_expires_at = now + timedelta(hours=retain)
                    log.old_password_discarded = False
                    log.save(
                        update_fields=["old_password_expires_at", "old_password_discarded"]
                    )
            apply_new_password(
                credential, new_enc=attempt.new_enc, now=now,
                cycle=attempt.cycle_hours, status=RotateStatus.SUCCESS,
            )
            message = "轮换成功"
            push = (credential.pk, log.pk)

        record_audit(credential, operator, AccessResult.SUCCESS, message, client_ip)

    if push:
        push_new_password(push[0], push[1], attempt.new_plain)
    return True, log, message


def _skip(attempt, outcome, operator, client_ip):
    """目标库太忙：本轮不动，凭证回到 idle 并延后到下一个错峰时段。"""
    now = timezone.now()
    reason = (outcome.reason or "目标库负载超阈值")[:512]
    with transaction.atomic():
        credential = OpsInstanceCredentialModel.objects.get(pk=attempt.credential_id)
        log = OpsPasswordRotateLogModel.objects.get(pk=attempt.log_id)
        if log.status != RotateLogStatus.PENDING:
            # 已被别的路径（超时收尾 / 人工）收尾，这里不再覆盖
            return False, log, reason

        transition(log, RotateLogStatus.SKIPPED, finished_at=now, error_msg=reason)
        credential.rotate_status = RotateStatus.IDLE
        credential.next_rotate_at = defer_until(now)
        credential.save(update_fields=["rotate_status", "next_rotate_at", "updated_at"])
        record_audit(
            credential, operator, AccessResult.SUCCESS, f"跳过本轮：{reason}"[:128], client_ip
        )
    return True, log, f"跳过本轮：{reason}"


def push_new_password(credential_id, log_id, new_plain):
    """事务外推送新口令到配置中心，并把结果记在日志行上。

    confirm（影子账号确认）也走这里，所以做成公开函数。
    """
    credential = (
        OpsInstanceCredentialModel.objects.select_related("instance")
        .filter(pk=credential_id)
        .first()
    )
    log = OpsPasswordRotateLogModel.objects.filter(pk=log_id).first()
    if credential is None or log is None:
        return
    try:
        result = push_rotated_credential(
            credential, log, new_plain, log.old_password_expires_at
        )
    except Exception:
        logger.exception("配置中心推送异常 credential=%s", credential_id)
        return
    if result.get("skipped"):
        return
    log.webhook_notified = bool(result.get("sent"))
    log.webhook_error = (result.get("error") or "")[:255]
    log.save(update_fields=["webhook_notified", "webhook_error"])
