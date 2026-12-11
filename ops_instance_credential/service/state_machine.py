"""轮换日志的状态机：唯一允许写 log.status 的地方。

旧实现里 rotate / confirm / expire 三处各自 `log.status = ...` + `save()`，
状态合法性只能靠人读代码判断；这里用一张转移表把规则变成可执行断言。
"""

from common.models.bussiness_models import RotateLogStatus as Status

# 只列「能去哪」；同状态写入（重复收尾）默认允许，便于幂等重跑
ALLOWED_TRANSITIONS = {
    Status.PENDING: {
        Status.DUAL_PASSWORD_SET,
        Status.SHADOW_ACCOUNT_CREATED,
        # 低版本 MySQL / MariaDB 无 RETAIN CURRENT PASSWORD，直接改密即完成
        Status.COMMITTED,
        Status.DB_FAILED,
        Status.ROLLBACK,
        # 目标库负载超阈值：本轮不动，延后到下一个错峰时段
        Status.SKIPPED,
    },
    Status.DUAL_PASSWORD_SET: {
        Status.COMMITTED,
        Status.APP_SWITCHED,
        Status.SWITCH_TIMEOUT,
        Status.DB_FAILED,
        Status.ROLLBACK,
    },
    Status.SHADOW_ACCOUNT_CREATED: {
        Status.APP_SWITCHED,
        Status.SWITCH_TIMEOUT,
        Status.DB_FAILED,
        Status.ROLLBACK,
    },
    Status.APP_SWITCHED: {Status.COMMITTED, Status.DB_FAILED, Status.ROLLBACK},
    Status.LOCAL_SYNC_FAILED: {Status.DB_FAILED, Status.ROLLBACK},
    # 终态：重复收尾只允许写自己
    Status.COMMITTED: set(),
    Status.ROLLBACK: set(),
    Status.DB_FAILED: set(),
    Status.SWITCH_TIMEOUT: set(),
    Status.SKIPPED: set(),
}


class IllegalTransition(Exception):
    """非法状态流转：说明某条用例漏了前置校验，直接暴露而不是静默写坏数据。"""


def can_transition(src, dst):
    if src == dst:
        return True
    return dst in ALLOWED_TRANSITIONS.get(src, set())


def transition(log, to_status, **fields):
    """校验后一次性写库，返回 log。fields 里不要重复传 status。

    只更新显式传入的字段，避免把并发改动（如 updated_by）覆盖掉。
    """
    if not can_transition(log.status, to_status):
        raise IllegalTransition(f"轮换日志 {log.pk} 不允许 {log.status} -> {to_status}")
    log.status = to_status
    update_fields = ["status"]
    for name, value in fields.items():
        setattr(log, name, value)
        update_fields.append(name)
    log.save(update_fields=update_fields)
    return log
