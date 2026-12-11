"""超时收尾用例：等待外部确认超过阈值后自动收口。

影子账号 -> 清理影子账号、状态转 switch_timeout、凭证记失败并退避；
双密码   -> 直接丢弃旧口令、状态转 committed、凭证记成功。

旧实现里这段与 rotate 的失败收尾各写一遍（口径已经漂移），
现在统一走 audit.fail 与 state_machine。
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
from ops_instance_credential.service.locks import lock_credential
from ops_instance_credential.service.policy import (
    PENDING_CONFIRM_STATUSES,
    cycle_hours,
    get_policy,
    next_slot,
)
from ops_instance_credential.service.remote import get_backend
from ops_instance_credential.service.state_machine import transition
from ops_password_rotate_log.models import OpsPasswordRotateLogModel

logger = logging.getLogger(__name__)


@dataclass
class _Expired:
    log_id: int
    credential_id: int
    instance_id: int
    db_username: str
    shadow_username: str
    status: str


def _candidates(cutoff):
    """只取 id，避免把一批 ORM 对象连同关联表一直拿在手里。"""
    return list(
        OpsPasswordRotateLogModel.objects.filter(
            status__in=PENDING_CONFIRM_STATUSES, started_at__lte=cutoff
        ).values_list("pk", flat=True)
    )


def _load(log_id, cutoff):
    """段 A：锁日志与凭证并复核是否仍然超时未处理。"""
    with transaction.atomic():
        try:
            log = OpsPasswordRotateLogModel.objects.select_for_update().get(pk=log_id)
        except OpsPasswordRotateLogModel.DoesNotExist:
            return None, None
        if log.status not in PENDING_CONFIRM_STATUSES or log.started_at > cutoff:
            return None, None
        if not log.credential_id:
            return None, None

        credential, error = lock_credential(log.credential_id)
        if error:
            logger.info("超时收尾跳过 log=%s：%s", log.pk, error)
            return None, None

        return _Expired(
            log_id=log.pk,
            credential_id=credential.pk,
            instance_id=credential.instance_id,
            db_username=log.db_username,
            shadow_username=log.shadow_username,
            status=log.status,
        ), None


def _clean_remote(item):
    """段 B：影子账号清理；双密码不动远端。"""
    if item.instance_id is None:
        raise RuntimeError("凭证未绑定实例")
    backend = get_backend(OpsDbInstanceModel.objects.get(pk=item.instance_id))
    if item.status == RotateLogStatus.SHADOW_ACCOUNT_CREATED:
        return backend.drop_shadow(item.shadow_username)
    # 双密码超时确认：旧口令不在这里丢弃，保留期满由回收任务统一 DISCARD，
    # 这样「超时自动提交」也不会瞬间打断还在用旧口令的连接池。
    return True


def _rollback_expired(item, cleaned, now):
    """影子账号超时：状态留 switch_timeout 痕迹，凭证记失败并排重试。"""
    detail = "影子账号已清理" if cleaned else "影子账号清理失败，请人工检查"
    with transaction.atomic():
        credential = OpsInstanceCredentialModel.objects.select_for_update().get(
            pk=item.credential_id
        )
        log = OpsPasswordRotateLogModel.objects.select_for_update().get(pk=item.log_id)
        return fail_rotation(
            credential=credential,
            log=log,
            message="应用切换确认超时",
            operator="system-timeout",
            shadow_username=item.shadow_username,
            final_status=RotateLogStatus.SWITCH_TIMEOUT,
            bump_retry=False,
            rollback_result=(cleaned, detail),
            now=now,
        )


def _commit_expired(item, now):
    """双密码超时：直接提交，凭证回到正常周期。"""
    with transaction.atomic():
        credential = OpsInstanceCredentialModel.objects.select_for_update().get(
            pk=item.credential_id
        )
        log = OpsPasswordRotateLogModel.objects.select_for_update().get(pk=item.log_id)

        transition(log, RotateLogStatus.APP_SWITCHED)
        transition(
            log,
            RotateLogStatus.COMMITTED,
            finished_at=now,
            error_msg="应用切换确认超时，已自动提交",
        )
        # 旧口令仍按保留期存活，到期由回收任务 DISCARD
        retain = max(0, get_policy().dual_retain_hours)
        if retain and not log.old_password_expires_at:
            log.old_password_expires_at = now + timedelta(hours=retain)
            log.old_password_discarded = False
            log.save(update_fields=["old_password_expires_at", "old_password_discarded"])
        credential.rotate_status = RotateStatus.SUCCESS
        credential.next_rotate_at = next_slot(credential, now, cycle_hours(credential))
        credential.save(
            update_fields=["rotate_status", "next_rotate_at", "updated_at"]
        )
        record_audit(
            credential, "system-timeout", AccessResult.SUCCESS, "双密码确认超时，已自动提交"
        )
    return True


def expire_pending_rotations(now=None):
    """等待确认超时收尾。返回 {"committed", "rolled_back"}。"""
    now = now or timezone.now()
    cutoff = now - timedelta(minutes=get_policy().switch_timeout_minutes)

    ok_count, fail_count = 0, 0
    for log_id in _candidates(cutoff):
        item, _ = _load(log_id, cutoff)
        if item is None:
            continue
        try:
            cleaned = _clean_remote(item)
        except Exception as exc:
            logger.warning("超时收尾远端处理失败 log=%s：%s", log_id, exc)
            cleaned = False

        if item.status == RotateLogStatus.SHADOW_ACCOUNT_CREATED:
            _rollback_expired(item, cleaned, now)
            fail_count += 1
        else:
            try:
                _commit_expired(item, now)
                ok_count += 1
            except Exception:
                logger.exception("双密码超时提交失败 log=%s", log_id)
                fail_count += 1

    logger.info("待确认轮换收尾：提交 %d，回滚 %d", ok_count, fail_count)
    return {"committed": ok_count, "rolled_back": fail_count}
