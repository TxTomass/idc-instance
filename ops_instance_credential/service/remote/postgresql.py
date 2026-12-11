"""PostgreSQL 后端：ALTER ROLE + 角色权限复制。"""

import logging

from common.models.bussiness_models import DbType
from ops_instance_credential.service.remote.base import (
    RotationBackend,
    RotationBackendError,
    admin_credentials,
    shadow_username,
)

logger = logging.getLogger(__name__)


def _connect(host, port, user, password, dbname="postgres"):
    try:
        import psycopg2
    except ImportError as exc:
        raise RotationBackendError(
            "缺少 PostgreSQL 驱动：请在镜像里安装 psycopg2-binary"
        ) from exc
    try:
        return psycopg2.connect(
            host=host, port=int(port), user=user, password=password,
            dbname=dbname, connect_timeout=5,
        )
    except Exception as exc:
        raise RotationBackendError(f"连接 PostgreSQL 失败：{exc}") from exc


class PostgresBackend(RotationBackend):
    """PostgreSQL 没有双密码过渡，只能影子账号或直接改密。"""

    def _admin(self):
        user, password = admin_credentials(self.instance)
        conn = _connect(self.host, self.port, user, password)
        conn.autocommit = True
        return conn

    def verify_login(self, username, password):
        conn = _connect(self.host, self.port, username, password)
        conn.close()
        return True

    def health(self):
        """已用会话 / 活跃会话 vs 阈值。统计时扣掉自己这条管理连接。"""
        from ops_instance_credential.service.health import evaluate

        conn = self._admin()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT count(*) FROM pg_stat_activity")
                connected = max(0, int(cur.fetchone()[0]) - 1)
                cur.execute(
                    "SELECT count(*) FROM pg_stat_activity WHERE state = 'active'"
                )
                running = int(cur.fetchone()[0])
                cur.execute("SHOW max_connections")
                max_conn = int(cur.fetchone()[0])
        except Exception as exc:
            raise RotationBackendError(f"读取 PostgreSQL 健康指标失败：{exc}") from exc
        finally:
            conn.close()
        return evaluate(connected, running, max_conn)

    def rotate(self, username, new_password, old_password=None):
        from psycopg2 import sql

        conn = self._admin()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    sql.SQL("ALTER ROLE {} PASSWORD %s").format(sql.Identifier(username)),
                    [new_password],
                )
        except Exception as exc:
            raise RotationBackendError(f"PostgreSQL 改密失败：{exc}") from exc
        finally:
            conn.close()

        self.verify_login(username, new_password)
        logger.info("PG 改密并回读验证成功 %s:%s/%s", self.host, self.port, username)
        # PG 无 RETAIN CURRENT PASSWORD，old_password 参数仅为接口对齐
        return {"dual_supported": False}

    def discard_old_password(self, username):
        """PostgreSQL 不支持双密码过渡，无需收尾。"""
        return False

    def restore(self, username, old_password):
        if not old_password:
            raise RotationBackendError("缺少旧密码，无法回滚远端口令")
        from psycopg2 import sql

        conn = self._admin()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    sql.SQL("ALTER ROLE {} PASSWORD %s").format(sql.Identifier(username)),
                    [old_password],
                )
        finally:
            conn.close()
        self.verify_login(username, old_password)
        logger.info("已回滚口令 %s:%s/%s", self.host, self.port, username)
        return True

    def create_shadow(self, username, new_password):
        from psycopg2 import sql

        shadow = shadow_username(username, DbType.POSTGRESQL)
        conn = self._admin()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    sql.SQL("CREATE ROLE {} LOGIN PASSWORD %s").format(
                        sql.Identifier(shadow)
                    ),
                    [new_password],
                )
                # 复制角色成员关系
                cur.execute(
                    """SELECT r.rolname FROM pg_auth_members m
                       JOIN pg_roles r ON r.oid = m.roleid
                       WHERE m.member = (SELECT oid FROM pg_roles WHERE rolname = %s)""",
                    [username],
                )
                for (role,) in cur.fetchall():
                    cur.execute(
                        sql.SQL("GRANT {} TO {}").format(
                            sql.Identifier(role), sql.Identifier(shadow)
                        )
                    )
                # 复制当前库的表级权限
                cur.execute(
                    """SELECT table_schema, table_name, privilege_type
                       FROM information_schema.role_table_grants
                       WHERE grantee = %s""",
                    [username],
                )
                for schema, table, privilege in cur.fetchall():
                    cur.execute(
                        sql.SQL("GRANT {} ON TABLE {} TO {}").format(
                            sql.SQL(privilege),
                            sql.Identifier(schema, table),
                            sql.Identifier(shadow),
                        )
                    )
        except Exception as exc:
            raise RotationBackendError(f"PostgreSQL 创建影子账号失败：{exc}") from exc
        finally:
            conn.close()

        self.verify_login(shadow, new_password)
        logger.info("影子账号已创建并验证 %s:%s/%s -> %s", self.host, self.port, username, shadow)
        return shadow

    def commit_shadow(self, username, shadow_username, new_password):
        from psycopg2 import sql

        conn = self._admin()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    sql.SQL("REASSIGN OWNED BY {} TO {}").format(
                        sql.Identifier(username), sql.Identifier(shadow_username)
                    )
                )
                cur.execute(sql.SQL("DROP OWNED BY {}").format(sql.Identifier(username)))
                cur.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(username)))
                cur.execute(
                    sql.SQL("ALTER ROLE {} RENAME TO {}").format(
                        sql.Identifier(shadow_username), sql.Identifier(username)
                    )
                )
        except Exception as exc:
            raise RotationBackendError(f"PostgreSQL 影子账号提交失败：{exc}") from exc
        finally:
            conn.close()

        self.verify_login(username, new_password)
        logger.info("影子账号已提交 %s:%s/%s", self.host, self.port, username)
        return True

    def drop_shadow(self, shadow_username):
        if not shadow_username:
            return False
        from psycopg2 import sql

        try:
            user, password = admin_credentials(self.instance)
            conn = _connect(self.host, self.port, user, password)
            conn.autocommit = True
            try:
                with conn.cursor() as cur:
                    cur.execute(
                        sql.SQL("DROP OWNED BY {}").format(sql.Identifier(shadow_username))
                    )
                    cur.execute(
                        sql.SQL("DROP ROLE {}").format(sql.Identifier(shadow_username))
                    )
            finally:
                conn.close()
            return True
        except Exception as exc:
            logger.warning("清理影子账号 %s 失败：%s", shadow_username, exc)
            return False
