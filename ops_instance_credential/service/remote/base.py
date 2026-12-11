"""远端改密后端：接口约定与跨后端共用的定位逻辑。

设计约束（沿用原实现，未改动语义）：

1. 数据库类型取实例自身的 `db_type`，不依赖 cluster（实例可以没有 cluster）；
2. 从库 / 代理的 DDL 打到 `master_host:master_port`，避免在只读库上改密；
3. 管理凭据优先取实例上的加密字段，未配置时回退到环境变量
   `ROTATE_ADMIN_USER` / `ROTATE_ADMIN_PASSWORD`（演示环境）；
4. 所有原语「成功返回、失败抛 RotationBackendError」，
   由用例层统一写日志与回滚。

密码绝不会写进日志；错误信息只描述动作与库返回，不回显口令。
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field

from django.conf import settings

from common.models.bussiness_models import DbType
from common.security.crypto import decrypt_bytes


class RotationBackendError(RuntimeError):
    """远端改密失败（连接、权限、语法或回读验证失败）。"""


@dataclass
class HealthResult:
    """目标库健康度快照。ok=False 时本轮跳过，凭证延后到下个时段。"""

    ok: bool = True
    reason: str = ""
    metrics: dict = field(default_factory=dict)


def admin_credentials(instance):
    """(admin_user, admin_password)：实例字段优先，环境变量兜底。"""
    user = (instance.admin_user or "").strip()
    password = ""
    if instance.admin_password_enc:
        try:
            password = decrypt_bytes(
                bytes(instance.admin_password_enc), instance.admin_key_version
            )
        except Exception as exc:
            raise RotationBackendError(f"管理密码解密失败：{exc}") from exc
    if not user:
        user = getattr(settings, "ROTATE_ADMIN_USER", "") or ""
    if not password:
        password = getattr(settings, "ROTATE_ADMIN_PASSWORD", "") or ""
    if not user or not password:
        raise RotationBackendError(
            "未配置管理账号：请在实例上填写 admin_user/admin_password_enc，"
            "或设置 ROTATE_ADMIN_USER / ROTATE_ADMIN_PASSWORD"
        )
    return user, password


def target_address(instance):
    """从库/代理的改密打到主库；主库地址为空时退回实例自身。"""
    if instance.master_host:
        return instance.master_host, instance.master_port or instance.port
    return instance.host, instance.port


def resolve_db_type(instance):
    """实例上声明的数据库类型，非法值直接拒绝，避免走错后端。"""
    value = (instance.db_type or DbType.MYSQL).lower()
    if value not in DbType.values:
        raise RotationBackendError(f"不支持的数据库类型：{value}")
    return value


def shadow_username(username, db_type):
    """影子账号名：加后缀并保证不超过目标库标识符长度上限。"""
    import hashlib

    base = f"{username}_shadow"
    limit = 63 if db_type == DbType.POSTGRESQL else 32
    if len(base) <= limit:
        return base
    digest = hashlib.sha1(username.encode("utf-8")).hexdigest()[:8]
    return base[: limit - 9] + "_" + digest


class RotationBackend(ABC):
    """一种数据库一个实现：七个原语，语义与命名保持一致。"""

    def __init__(self, instance):
        self.instance = instance
        self.host, self.port = target_address(instance)
        self.db_type = resolve_db_type(instance)

    # --- 只读校验 ---------------------------------------------------------
    @abstractmethod
    def verify_login(self, username, password):
        """用目标账号 + 指定口令真实建连，确认口径已生效。"""

    # --- 健康度 -----------------------------------------------------------
    def health(self):
        """改密前的负载快照。默认放行，后端可覆盖为真实探测。"""
        return HealthResult(ok=True, reason="该后端未实现健康检查，跳过判定")

    # --- 双密码模式 -------------------------------------------------------
    @abstractmethod
    def rotate(self, username, new_password, old_password=None):
        """改目标账号口令，返回 {"dual_supported": bool}。"""

    @abstractmethod
    def discard_old_password(self, username):
        """双密码过渡收尾。不支持双密码时返回 False，不视为失败。"""

    @abstractmethod
    def restore(self, username, old_password):
        """回滚：把口令改回旧值并回读验证。"""

    # --- 影子账号模式 -----------------------------------------------------
    @abstractmethod
    def create_shadow(self, username, new_password):
        """建影子账号并复制权限，返回影子账号名。"""

    @abstractmethod
    def commit_shadow(self, username, shadow_username, new_password):
        """应用确认后：删旧账号、影子账号改名接管。"""

    @abstractmethod
    def drop_shadow(self, shadow_username):
        """回滚/超时：删除影子账号，失败返回 False 并记日志。"""
