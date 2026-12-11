"""MySQL 8 后端：RETAIN CURRENT PASSWORD 双密码 + 影子账号。"""

import logging
import re

from common.models.bussiness_models import DbType
from ops_instance_credential.service.remote.base import (
    RotationBackend,
    RotationBackendError,
    admin_credentials,
    shadow_username,
)

logger = logging.getLogger(__name__)


def _connect(host, port, user, password):
    try:
        import pymysql
    except ImportError as exc:
        raise RotationBackendError("缺少 MySQL 驱动：请安装 PyMySQL") from exc
    try:
        return pymysql.connect(
            host=host, port=int(port), user=user, password=password,
            connect_timeout=5, charset="utf8mb4", autocommit=True,
        )
    except Exception as exc:
        raise RotationBackendError(f"连接 MySQL 失败：{exc}") from exc


def _ident(name):
    """MySQL 单引号字符串（账号名在 GRANT/ALTER 里以 'user'@'%' 出现）。"""
    return "'" + str(name).replace("\\", "\\\\").replace("'", "''") + "'"


def _as_int(value):
    """SHOW STATUS 的值是字符串；异常值按 None 处理，交判定层放行。"""
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _pwd(password):
    """转义 MySQL 口令字面量。PyMySQL 2.x 把 escape_string 移到了 converters。"""
    try:
        from pymysql.converters import escape_string
    except ImportError:  # PyMySQL 1.x
        import pymysql

        escape_string = pymysql.escape_string
    return escape_string(password)


def _supports_dual_password(cur):
    """MySQL 8.0.22+ 支持 RETAIN CURRENT PASSWORD；MariaDB / 低版本不支持。"""
    try:
        cur.execute("SELECT VERSION()")
        version = cur.fetchone()[0] or ""
    except Exception:
        return False
    if "mariadb" in version.lower():
        return False
    match = re.match(r"(\d+)\.(\d+)\.(\d+)", version)
    if not match:
        return False
    major, minor, patch = (int(x) for x in match.groups())
    return (major, minor, patch) >= (8, 0, 22)


class MySQLBackend(RotationBackend):
    """账号名统一按 'user'@'%' 处理，与既有部署一致。"""

    def _admin(self):
        """管理员连接：调用方负责 close。"""
        user, password = admin_credentials(self.instance)
        return _connect(self.host, self.port, user, password)

    def verify_login(self, username, password):
        conn = _connect(self.host, self.port, username, password)
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
        finally:
            conn.close()
        return True

    def health(self):
        """已用连接 / 活跃线程 vs 阈值。取不到值按放行处理，不阻断轮换。"""
        from ops_instance_credential.service.health import evaluate

        conn = self._admin()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SHOW GLOBAL STATUS WHERE Variable_name IN "
                    "('Threads_connected','Threads_running')"
                )
                status = {str(r[0]).lower(): _as_int(r[1]) for r in cur.fetchall()}
                cur.execute("SELECT @@max_connections")
                max_conn = _as_int(cur.fetchone()[0])
        except Exception as exc:
            raise RotationBackendError(f"读取 MySQL 健康指标失败：{exc}") from exc
        finally:
            conn.close()
        return evaluate(
            status.get("threads_connected"), status.get("threads_running"), max_conn
        )

    def rotate(self, username, new_password, old_password=None):
        conn = self._admin()
        dual_supported = False
        try:
            with conn.cursor() as cur:
                dual_supported = _supports_dual_password(cur)
                pwd, user = _pwd(new_password), _ident(username)
                if dual_supported:
                    cur.execute(
                        f"ALTER USER {user}@'%' IDENTIFIED BY '{pwd}' "
                        "RETAIN CURRENT PASSWORD"
                    )
                else:
                    cur.execute(f"ALTER USER {user}@'%' IDENTIFIED BY '{pwd}'")
        except Exception as exc:
            raise RotationBackendError(f"MySQL 改密失败：{exc}") from exc
        finally:
            conn.close()

        self.verify_login(username, new_password)
        logger.info(
            "MySQL 改密并回读验证成功 %s:%s/%s (dual=%s)",
            self.host, self.port, username, dual_supported,
        )
        return {"dual_supported": dual_supported}

    def discard_old_password(self, username):
        conn = self._admin()
        try:
            with conn.cursor() as cur:
                cur.execute(f"ALTER USER {_ident(username)}@'%' DISCARD OLD PASSWORD")
            logger.info("已丢弃旧口令 %s:%s/%s", self.host, self.port, username)
            return True
        except Exception as exc:
            # 没有 secondary password / 版本不支持时按「无需处理」记警告
            logger.warning("丢弃旧口令跳过 %s:%s/%s：%s", self.host, self.port, username, exc)
            return False
        finally:
            conn.close()

    def restore(self, username, old_password):
        if not old_password:
            raise RotationBackendError("缺少旧密码，无法回滚远端口令")
        conn = self._admin()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    f"ALTER USER {_ident(username)}@'%' IDENTIFIED BY "
                    f"'{_pwd(old_password)}'"
                )
        finally:
            conn.close()
        self.verify_login(username, old_password)
        logger.info("已回滚口令 %s:%s/%s", self.host, self.port, username)
        return True

    def create_shadow(self, username, new_password):
        shadow = shadow_username(username, DbType.MYSQL)
        conn = self._admin()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    f"CREATE USER {_ident(shadow)}@'%' IDENTIFIED BY '{_pwd(new_password)}'"
                )
                cur.execute(f"SHOW GRANTS FOR {_ident(username)}@'%'")
                grants = [row[0] for row in cur.fetchall()]
                old_ref = f"{_ident(username)}@'%'"
                new_ref = f"{_ident(shadow)}@'%'"
                for grant in grants:
                    if old_ref in grant:
                        cur.execute(grant.replace(old_ref, new_ref))
        except Exception as exc:
            raise RotationBackendError(f"MySQL 创建影子账号失败：{exc}") from exc
        finally:
            conn.close()

        self.verify_login(shadow, new_password)
        logger.info("影子账号已创建并验证 %s:%s/%s -> %s", self.host, self.port, username, shadow)
        return shadow

    def commit_shadow(self, username, shadow_username, new_password):
        conn = self._admin()
        try:
            with conn.cursor() as cur:
                cur.execute(f"DROP USER {_ident(username)}@'%'")
                cur.execute(
                    f"RENAME USER {_ident(shadow_username)}@'%' TO {_ident(username)}@'%'"
                )
        except Exception as exc:
            raise RotationBackendError(f"MySQL 影子账号提交失败：{exc}") from exc
        finally:
            conn.close()

        self.verify_login(username, new_password)
        logger.info("影子账号已提交 %s:%s/%s", self.host, self.port, username)
        return True

    def drop_shadow(self, shadow_username):
        if not shadow_username:
            return False
        try:
            user, password = admin_credentials(self.instance)
            conn = _connect(self.host, self.port, user, password)
            try:
                with conn.cursor() as cur:
                    cur.execute(f"DROP USER {_ident(shadow_username)}@'%'")
            finally:
                conn.close()
            return True
        except Exception as exc:
            logger.warning("清理影子账号 %s 失败：%s", shadow_username, exc)
            return False
