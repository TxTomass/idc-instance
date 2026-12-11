"""远端改密后端的对外入口：按实例的 db_type 选实现。

加一种数据库只需在这里注册一行 + 新增一个实现类，
用例层完全不用改（旧实现里是六处 if/else）。
"""

from common.models.bussiness_models import DbType
from ops_instance_credential.service.remote.base import (
    RotationBackend,
    RotationBackendError,
    admin_credentials,
    resolve_db_type,
    shadow_username,
    target_address,
)
from ops_instance_credential.service.remote.mysql import MySQLBackend
from ops_instance_credential.service.remote.postgresql import PostgresBackend

BACKENDS = {
    DbType.MYSQL: MySQLBackend,
    DbType.POSTGRESQL: PostgresBackend,
}


def get_backend(instance):
    """按实例声明的 db_type 返回后端实例；类型非法或未注册直接报错。"""
    backend = BACKENDS.get(resolve_db_type(instance))
    if backend is None:
        raise RotationBackendError(f"未实现的数据库后端：{instance.db_type}")
    return backend(instance)


__all__ = [
    "RotationBackend",
    "RotationBackendError",
    "admin_credentials",
    "get_backend",
    "resolve_db_type",
    "shadow_username",
    "target_address",
]
