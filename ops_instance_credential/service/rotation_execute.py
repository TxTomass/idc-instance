"""轮换 B 段：健康度前置检查 + 真正的远端改密，全程无事务。

失败不抛异常，统一包成 Outcome 交给 C 段：
C 段既要做远端回滚，也要写库，需要知道「失败前做到哪一步」。

三类结果：
- skipped：目标库负载超阈值，本轮不动，凭证延后到下个错峰时段（不算失败）；
- error：远端改密失败，按需回滚（不算成功）；
- 其余：拿到 shadow / dual 结果，交 C 段落库。
"""

import logging
from dataclasses import dataclass, field
from typing import Optional

from common.models.bussiness_models import RotateMode
from ops_db_instance.models import OpsDbInstanceModel
from ops_instance_credential.service.policy import get_policy
from ops_instance_credential.service.remote import get_backend

logger = logging.getLogger(__name__)


@dataclass
class Outcome:
    """远端执行结果。error 非空即为失败，其余字段用于回滚决策。"""

    kind: str = ""
    shadow_username: str = ""
    dual_supported: bool = False
    need_restore: bool = False
    error: Optional[Exception] = None
    skipped: bool = False
    reason: str = ""
    metrics: dict = field(default_factory=dict)
    health_db_type: str = ""


def execute(attempt):
    """按轮换模式调用远端：影子账号 / 双密码。

    实例读取与健康探测都在 try 内：实例被硬删时也要走 C 段落库收尾，
    否则凭证会永久停在 ROTATING（due_queryset 与 prepare 都会拒绝它）。
    """
    try:
        instance = OpsDbInstanceModel.objects.filter(pk=attempt.instance_id).first()
        if instance is None:
            raise RuntimeError("凭证绑定的实例不存在或已被硬删除")
        backend = get_backend(instance)

        health = _probe_health(backend)
        if health is not None and not health.ok:
            logger.info(
                "凭证 %s 跳过本轮：目标库 %s:%s %s",
                attempt.credential_id, backend.host, backend.port, health.reason,
            )
            return Outcome(
                kind="skipped", skipped=True, reason=health.reason,
                metrics=health.metrics, health_db_type=backend.db_type,
            )

        if attempt.rotate_mode == RotateMode.SHADOW_ACCOUNT:
            shadow = backend.create_shadow(attempt.db_username, attempt.new_plain)
            return Outcome(kind="shadow", shadow_username=shadow)

        result = backend.rotate(attempt.db_username, attempt.new_plain, attempt.old_plain)
        dual_supported = bool(result.get("dual_supported"))
        wait_confirm = dual_supported and get_policy().wait_dual_confirm
        if dual_supported and not wait_confirm:
            # 旧口令不再立刻丢弃：保留 ROTATE_DUAL_RETAIN_HOURS 给应用热更新，
            # 到期由 discard_old_passwords 任务统一回收。
            logger.info(
                "旧口令保留 %sh 待应用切换：%s:%s/%s",
                get_policy().dual_retain_hours, backend.host, backend.port,
                attempt.db_username,
            )
        return Outcome(kind="dual", dual_supported=dual_supported, need_restore=True)
    except Exception as exc:
        logger.exception("凭证 %s 远端改密失败", attempt.credential_id)
        # 与原实现一致：改密调用本身失败时不动远端，避免把口令改到未知状态
        return Outcome(error=exc, need_restore=False)


def _probe_health(backend):
    """健康探测本身失败不阻断轮换：拿不到指标就当健康，只记告警。"""
    try:
        return backend.health()
    except Exception as exc:
        logger.warning(
            "目标库健康检查失败，按放行处理 %s:%s：%s",
            backend.host, backend.port, exc,
        )
        return None
