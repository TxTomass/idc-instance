"""轮换覆盖巡检。

`auto_rotate=False` 是唯一的豁免开关；没有巡检时它会静默失效——
某个实例的账号全被关掉自动轮换后，系统不会主动提示，直到有人查报表才发现。

巡检两类缺口：

1. **未被覆盖的实例**：实例未删除，但名下没有一条 `auto_rotate=True` 的凭证；
2. **孤立凭证**：未绑定实例，或绑定到已软删实例的凭证——前者轮换直接跳过，
   后者仍会尝试连接已删除实例，需要人工清理凭证或恢复实例。

缺口只写 ERROR 日志（容器日志 / 日志采集器可直接告警），不新建数据表。
"""

import logging

from django.db.models import Exists, OuterRef, Q

from ops_db_instance.models import OpsDbInstanceModel
from ops_instance_credential.models import OpsInstanceCredentialModel

logger = logging.getLogger(__name__)

# 日志里最多展示多少条明细，避免一次巡检刷屏；总数仍然完整返回
DETAIL_LIMIT = 50


def _uncovered_instances():
    """未删除、且没有任何 auto_rotate=True 凭证的实例。"""
    rotating = OpsInstanceCredentialModel.objects.filter(
        instance=OuterRef("pk"), auto_rotate=True
    )
    return (
        OpsDbInstanceModel.objects.filter(is_deleted=False)
        .annotate(has_rotating=Exists(rotating))
        .filter(has_rotating=False)
    )


def _orphan_credentials():
    """绑定不到有效实例的凭证：空实例，或实例已软删。"""
    return OpsInstanceCredentialModel.objects.filter(
        Q(instance__isnull=True) | Q(instance__is_deleted=True)
    )


def audit_rotation_coverage(detail_limit=DETAIL_LIMIT):
    """返回覆盖缺口摘要，并把缺口写进 ERROR 日志。"""
    uncovered_qs = _uncovered_instances()
    orphan_qs = _orphan_credentials()
    uncovered_total = uncovered_qs.count()
    orphan_total = orphan_qs.count()

    uncovered = list(
        uncovered_qs.order_by("id").values_list("id", "host", "port")[:detail_limit]
    )
    orphans = list(
        orphan_qs.order_by("id").values_list("id", "db_username")[:detail_limit]
    )

    if uncovered_total:
        logger.error(
            "轮换覆盖缺口：%d 个实例没有任何 auto_rotate=True 的凭证（展示前 %d 个）",
            uncovered_total,
            len(uncovered),
        )
        for instance_id, host, port in uncovered:
            logger.error("  - 实例 %s（%s:%s）没有可自动轮换的凭证", instance_id, host, port)

    if orphan_total:
        logger.error(
            "轮换覆盖缺口：%d 条凭证未绑定有效实例（展示前 %d 条）",
            orphan_total,
            len(orphans),
        )
        for credential_id, db_username in orphans:
            logger.error(
                "  - 凭证 %s（%s）绑定的实例不存在或已删除，轮换会失败或空转，请清理",
                credential_id,
                db_username,
            )

    return {
        "checked_instances": OpsDbInstanceModel.objects.filter(is_deleted=False).count(),
        "uncovered_instances": uncovered_total,
        "uncovered_instance_ids": [row[0] for row in uncovered],
        "orphan_credentials": orphan_total,
        "orphan_credential_ids": [row[0] for row in orphans],
        "healthy": not (uncovered_total or orphan_total),
    }
