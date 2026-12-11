"""凭证行锁：三个用例（轮换 / 确认 / 超时收尾）共用。

已有轮换在跑时直接跳过，而不是排队后再改一次口令，
所以依赖 `SELECT ... FOR UPDATE SKIP LOCKED`：

- MySQL 8.0.1+ / MariaDB 10.6+ / PostgreSQL 9.5+ 支持；
- 不支持该语法的引擎**直接报错**，不做「退化为普通 FOR UPDATE」的降级——
  普通 FOR UPDATE 会排队等锁，失去「跳过」语义；更危险的是 SQLite 这类引擎
  连 FOR UPDATE 都会被 Django 静默忽略，等于完全没加锁，并发下两个执行体都会进
  prepare。宁可启动即报错，也不要线上静默跑错。
"""

from django.db import connection

from ops_instance_credential.models import OpsInstanceCredentialModel


def supports_skip_locked():
    return (
        connection.features.has_select_for_update
        and connection.features.has_select_for_update_skip_locked
    )


def lock_credential(pk):
    """返回 (credential, error_message)；error 非空时 credential 为 None。"""
    if not supports_skip_locked():
        raise RuntimeError(
            f"当前数据库后端（{connection.vendor}）不支持 SELECT ... FOR UPDATE SKIP LOCKED，"
            "密码轮换需要 MySQL 8.0.1+ / MariaDB 10.6+ / PostgreSQL 9.5+"
        )

    if not OpsInstanceCredentialModel.objects.filter(pk=pk).exists():
        return None, "凭证不存在"

    try:
        credential = (
            OpsInstanceCredentialModel.objects.select_for_update(skip_locked=True).get(pk=pk)
        )
    except OpsInstanceCredentialModel.DoesNotExist:
        return None, "该凭证正在轮换中，已跳过"
    return credential, None
