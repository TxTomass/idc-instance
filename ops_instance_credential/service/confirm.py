"""应用切换确认用例：把待确认的轮换收口成 committed。

双密码：DISCARD OLD PASSWORD -> committed；
影子账号：删旧账号、影子账号改名接管、本地换新口令 -> committed。
已 committed 的日志幂等返回成功。

远端动作同样放在事务外，只在事务里做状态校验与落库。
"""

import logging
from dataclasses import dataclass
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from common.models.bussiness_models import AccessResult, RotateLogStatus, RotateStatus
from ops_db_instance.models import OpsDbInstanceModel
from ops_instance_credential.models import OpsInstanceCredentialModel
from ops_instance_credential.service.audit import (
    fail_rotation,
    record_audit,
    rollback_remote,
)
from ops_instance_credential.service.crypto import decrypt_bytes
from ops_instance_credential.service.locks import lock_credential
from ops_instance_credential.service.policy import (
    PENDING_CONFIRM_STATUSES,
    cycle_hours,
    get_policy,
)
from ops_instance_credential.service.remote import get_backend
from ops_instance_credential.service.rotation_finalize import (
    apply_new_password,
    push_new_password,
)
from ops_instance_credential.service.state_machine import transition
from ops_password_rotate_log.models import OpsPasswordRotateLogModel

logger = logging.getLogger(__name__)


@dataclass
class _Pending:
    log_id: int
    credential_id: int
    instance_id: int
    db_username: str
    shadow_username: str
    status: str
    new_plain: str


def _load(log_id):
    """段 A：锁日志与凭证，校验状态并解出新口令。

    返回 (snapshot, result)；result 非空表示可以直接返回给调用方。
    """
    with transaction.atomic():
        try:
            log = OpsPasswordRotateLogModel.objects.select_for_update().get(pk=log_id)
        except OpsPasswordRotateLogModel.DoesNotExist:
            return None, (False, None, "轮换日志不存在")

        if log.status == RotateLogStatus.COMMITTED:
            return None, (True, log, "已确认，无需重复操作")
        if log.status not in PENDING_CONFIRM_STATUSES:
            return None, (False, log, f"当前状态 {log.status} 不允许确认")
        if not log.credential_id:
            return None, (False, log, "日志未关联凭证")

        credential, error = lock_credential(log.credential_id)
        if error:
            return None, (False, log, f"凭证状态冲突：{error}")

        new_plain = ""
        if log.new_password_enc:
            try:
                new_plain = decrypt_bytes(log.new_password_enc, credential.key_version)
            except Exception as exc:
                return None, (False, log, f"新密码解密失败，无法确认：{exc}")

        snapshot = _Pending(
            log_id=log.pk,
            credential_id=credential.pk,
            instance_id=credential.instance_id,
            db_username=log.db_username,
            shadow_username=log.shadow_username,
            status=log.status,
            new_plain=new_plain,
        )
    return snapshot, None


def _call_remote(snapshot):
    """段 B：提交影子账号；双密码只做本地收尾，不动远端旧口令。"""
    if snapshot.instance_id is None:
        raise RuntimeError("凭证未绑定实例")
    backend = get_backend(OpsDbInstanceModel.objects.get(pk=snapshot.instance_id))
    if snapshot.status == RotateLogStatus.SHADOW_ACCOUNT_CREATED:
        backend.commit_shadow(
            snapshot.db_username, snapshot.shadow_username, snapshot.new_plain
        )
        return
    # 双密码：旧口令不在这里丢弃。保留 ROTATE_DUAL_RETAIN_HOURS 给应用热更新，
    # 到期由 scheduled_discard_old_passwords 统一回收，避免确认瞬间旧连接池全断。


def _finish(snapshot, operator, client_ip):
    """段 C：写状态、本地换新口令、审计。"""
    now = timezone.now()
    with transaction.atomic():
        log = OpsPasswordRotateLogModel.objects.select_for_update().get(pk=snapshot.log_id)
        credential = OpsInstanceCredentialModel.objects.select_for_update().get(
            pk=snapshot.credential_id
        )

        if log.status == RotateLogStatus.COMMITTED:
            return True, log, "已确认，无需重复操作"
        if log.status != snapshot.status:
            return False, log, f"状态已变为 {log.status}，本次确认放弃"

        if snapshot.status == RotateLogStatus.SHADOW_ACCOUNT_CREATED:
            transition(log, RotateLogStatus.APP_SWITCHED)
            apply_new_password(
                credential,
                new_enc=bytes(log.new_password_enc),
                now=now,
                cycle=cycle_hours(credential),
                status=RotateStatus.SUCCESS,
            )

        # 双密码确认后同样不立刻丢弃旧口令，补一个保留期交给定时任务回收
        if snapshot.status == RotateLogStatus.DUAL_PASSWORD_SET:
            retain = max(0, get_policy().dual_retain_hours)
            if retain and not log.old_password_expires_at:
                log.old_password_expires_at = now + timedelta(hours=retain)
                log.old_password_discarded = False
                log.save(
                    update_fields=["old_password_expires_at", "old_password_discarded"]
                )

        transition(log, RotateLogStatus.COMMITTED, error_msg="", finished_at=now)
        record_audit(
            credential, operator, AccessResult.SUCCESS, "应用切换已确认，轮换提交", client_ip
        )
        return True, log, "已确认并完成轮换"


def confirm_app_switched(log_id, operator="", client_ip=None):
    """确认应用已切到新口令/影子账号，完成轮换收尾。返回 (ok, log, message)。"""
    snapshot, result = _load(log_id)
    if result is not None:
        return result

    try:
        _call_remote(snapshot)
    except Exception as exc:
        logger.exception("确认应用切换失败 log=%s", log_id)
        rollback_result = rollback_remote(
            OpsDbInstanceModel.objects.filter(pk=snapshot.instance_id).first(),
            snapshot.db_username,
            snapshot.shadow_username
            if snapshot.status == RotateLogStatus.SHADOW_ACCOUNT_CREATED
            else None,
            restore_old=False,
        )
        now = timezone.now()
        with transaction.atomic():
            credential = OpsInstanceCredentialModel.objects.select_for_update().get(
                pk=snapshot.credential_id
            )
            log = OpsPasswordRotateLogModel.objects.select_for_update().get(
                pk=snapshot.log_id
            )
            return fail_rotation(
                credential=credential,
                log=log,
                message=f"应用切换确认失败：{exc}",
                operator=operator,
                client_ip=client_ip,
                shadow_username=(
                    snapshot.shadow_username
                    if snapshot.status == RotateLogStatus.SHADOW_ACCOUNT_CREATED
                    else None
                ),
                rollback_result=rollback_result,
                now=now,
            )

    ok, log, message = _finish(snapshot, operator, client_ip)
    if ok and log is not None and not log.webhook_notified:
        # 影子账号此刻才真正可用，推送放在这里；幂等重入时补推失败的那次
        push_new_password(snapshot.credential_id, log.pk, snapshot.new_plain)
    return ok, log, message
