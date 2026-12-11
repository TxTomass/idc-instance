"""轮换 A 段：加锁校验 + 建日志。

这是唯一持锁的事务，里面只做读校验与两次写（凭证置 ROTATING、日志置 PENDING），
毫秒级结束；远端改密在 B 段，不在这个事务里。
"""

import logging
from dataclasses import dataclass

from django.db import transaction
from django.utils import timezone

from common.models.bussiness_models import RotateLogStatus, RotateStatus
from ops_instance_credential.models import OpsInstanceCredentialModel
from ops_instance_credential.service.crypto import (
    decrypt_bytes,
    encrypt_bytes,
    generate_strong_password,
    sha256_hex,
)
from ops_instance_credential.service.locks import lock_credential
from ops_instance_credential.service.policy import cycle_hours, get_policy
from ops_password_rotate_log.models import OpsPasswordRotateLogModel

logger = logging.getLogger(__name__)


@dataclass
class Attempt:
    """A 段产出的执行凭据：只带 id 与明文，不带 ORM 对象。

    跨事务持有 ORM 对象容易读到过期状态，所以 B/C 段一律按 id 重新取。
    """

    credential_id: int
    instance_id: int
    log_id: int
    db_username: str
    rotate_mode: str
    cycle_hours: int
    old_plain: str
    new_plain: str
    new_enc: bytes


def prepare(credential, trigger_type, operator, force):
    """加锁校验并建日志。返回 (Attempt, error)；error 非空表示本次不轮换。"""
    policy = get_policy()
    with transaction.atomic():
        locked, error = lock_credential(credential.pk)
        if error:
            return None, error
        if locked is None:
            return None, "凭证不存在"

        if not force and not locked.auto_rotate:
            return None, "该凭证未开启自动轮换"
        if locked.rotate_status == RotateStatus.ROTATING:
            return None, "该凭证正在轮换中，已跳过"
        if locked.instance_id is None:
            return None, "凭证未绑定实例"

        now = timezone.now()
        old_enc = locked.password_enc
        old_plain = ""
        try:
            old_plain = decrypt_bytes(old_enc, locked.key_version)
        except Exception as exc:
            logger.warning("凭证 %s 旧密码解密失败：%s", locked.pk, exc)

        # 上一次是 DB_FAILED 才继承重试次数，形成连续失败的退避序列
        previous = (
            OpsPasswordRotateLogModel.objects.filter(credential=locked)
            .order_by("-id")
            .first()
        )
        retry_count = (
            (previous.retry_count or 0)
            if previous and previous.status == RotateLogStatus.DB_FAILED
            else 0
        )

        locked.rotate_status = RotateStatus.ROTATING
        locked.save(update_fields=["rotate_status", "updated_at"])

        log = OpsPasswordRotateLogModel.objects.create(
            credential=locked,
            db_username=locked.db_username,
            old_password_enc=old_enc,
            old_password_hash=sha256_hex(old_plain),
            status=RotateLogStatus.PENDING,
            trigger_type=trigger_type,
            operator=(operator or "")[:32],
            started_at=now,
            retry_count=retry_count,
        )

        new_plain = generate_strong_password(policy.new_password_length)
        attempt = Attempt(
            credential_id=locked.pk,
            instance_id=locked.instance_id,
            log_id=log.pk,
            db_username=locked.db_username,
            rotate_mode=locked.rotate_mode,
            cycle_hours=cycle_hours(locked, policy),
            old_plain=old_plain,
            new_plain=new_plain,
            new_enc=encrypt_bytes(new_plain),
        )
    return attempt, None
