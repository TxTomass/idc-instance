"""旧口令到期回收：保留期结束后 DISCARD OLD PASSWORD。

双密码模式改密后，MySQL 会同时接受新旧两个口令（RETAIN CURRENT PASSWORD）。
保留 ROTATE_DUAL_RETAIN_HOURS（默认 12h）是给应用热更新和连接池软驱逐留窗口；
窗口过了就必须回收，否则旧口令等于永久后门。

幂等：DISCARD 重复执行不报错（MySQL 返回 warning），失败只记日志、保持未回收，
下一轮再试；超过宽限期仍未成功则标记已放弃并留告警，避免无限重试占住扫描名额。
"""

import logging
from datetime import timedelta

from django.utils import timezone

from common.models.bussiness_models import DbType, RotateLogStatus
from ops_db_instance.models import OpsDbInstanceModel
from ops_instance_credential.service.policy import get_policy
from ops_instance_credential.service.remote import get_backend
from ops_password_rotate_log.models import OpsPasswordRotateLogModel

logger = logging.getLogger(__name__)

# 过了保留期再宽限这么多天还回收不了，就标记放弃并告警（避免永久占用扫描名额）
GIVE_UP_DAYS = 7


def _candidates(now, limit):
    return list(
        OpsPasswordRotateLogModel.objects.filter(
            status=RotateLogStatus.COMMITTED,
            old_password_discarded=False,
            old_password_expires_at__isnull=False,
            old_password_expires_at__lte=now,
        )
        .order_by("old_password_expires_at")
        .values_list("pk", "credential_id", "instance", "db_username", "old_password_expires_at")[
            :limit
        ]
    )


def discard_expired_old_passwords(now=None):
    """扫描到期的旧口令并回收。返回 {"discarded", "failed", "given_up"}。"""
    now = now or timezone.now()
    limit = max(1, get_policy().scan_limit)
    discarded = failed = given_up = 0

    for log_id, credential_id, instance_id, db_username, expires_at in _candidates(now, limit):
        instance = OpsDbInstanceModel.objects.filter(pk=instance_id).first()
        if instance is None:
            logger.warning("旧口令回收跳过 log=%s：实例 %s 不存在", log_id, instance_id)
            _mark(log_id, discounted=False, error="实例不存在")
            failed += 1
            continue

        try:
            ok = get_backend(instance).discard_old_password(db_username)
        except Exception as exc:
            logger.warning("旧口令回收失败 log=%s %s：%s", log_id, db_username, exc)
            _mark(log_id, discounted=False, error=str(exc))
            failed += 1
            continue

        if not ok:
            # PostgreSQL 不支持双密码，discard 返回 False 属正常；MySQL 失败才需要重试
            if (instance.db_type or "").lower() == DbType.MYSQL:
                _mark(log_id, discounted=False, error="DISCARD 未生效")
                failed += 1
            else:
                _mark(log_id, discounted=True)
                discarded += 1
            continue

        _mark(log_id, discounted=True)
        discarded += 1
        logger.info(
            "旧口令已回收 log=%s instance=%s user=%s（保留至 %s）",
            log_id, instance_id, db_username, expires_at,
        )

    # 宽限期过后仍回收不了：标记放弃，留给人工排查
    stale_before = now - timedelta(days=GIVE_UP_DAYS)
    give_up_ids = list(
        OpsPasswordRotateLogModel.objects.filter(
            status=RotateLogStatus.COMMITTED,
            old_password_discarded=False,
            old_password_expires_at__isnull=False,
            old_password_expires_at__lte=stale_before,
        ).values_list("pk", flat=True)[:limit]
    )
    for log_id in give_up_ids:
        _mark(log_id, discounted=True, error=f"超过 {GIVE_UP_DAYS} 天未能回收，已放弃自动重试")
        given_up += 1
        logger.error("旧口令回收放弃 log=%s：已超过宽限期，请人工 DISCARD OLD PASSWORD", log_id)

    if discarded or failed or given_up:
        logger.info(
            "旧口令回收结束：成功 %d，失败 %d，放弃 %d", discarded, failed, given_up
        )
    return {"discarded": discarded, "failed": failed, "given_up": given_up}


def _mark(log_id, *, discounted, error=""):
    """只更新回收标记，不碰轮换状态。"""
    fields = {"old_password_discarded": discounted}
    if error or discounted:
        fields["discard_error"] = (error or "")[:255]
    OpsPasswordRotateLogModel.objects.filter(pk=log_id).update(**fields)
