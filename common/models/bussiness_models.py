
from django.db import models

class InstanceStatus(models.TextChoices):
    # 实例状态
    ONLINE = 'online', '在线'
    OFFLINE = 'offline', '离线'
    UNKNOWN = 'unknown', '未知'
    MAINTENANCE = 'maintenance', '维护中'


class DbRole(models.TextChoices):
    # 数据库角色
    MASTER = 'master', '主库'
    SLAVE = 'slave', '从库'
    PROXY = 'proxy', '代理'


class DbType(models.TextChoices):
    """实例自身的数据库类型。实例允许无 cluster，故类型必须落在实例上。"""
    MYSQL = 'mysql', 'MySQL'
    POSTGRESQL = 'postgresql', 'PostgreSQL'


class AccountType(models.TextChoices):
    # 账号类型。账号体系已统一为运维管理员（OPS）：所有凭证按同一套策略轮换，
    # 不再按类型豁免。其余取值仅为兼容历史数据保留，不再有业务含义。
    OPS = 'ops', '运维管理员'


class RotateMode(models.TextChoices):
    DUAL_PASSWORD = 'dual_password', '双密码过渡'
    SHADOW_ACCOUNT = 'shadow_account', '影子账号交替'


class DualAccountStatus(models.TextChoices):
    ACTIVE = 'active', '使用中'
    INACTIVE = 'inactive', '备用'


class RotateStatus(models.TextChoices):
    IDLE = 'idle', '空闲'
    ROTATING = 'rotating', '轮换中'
    SUCCESS = 'success', '成功'
    FAILED = 'failed', '失败'


class RotateLogStatus(models.TextChoices):
    PENDING = 'pending', '待执行'
    SKIPPED = 'skipped', '本轮跳过'
    DB_FAILED = 'db_failed', '远端改密失败'
    DUAL_PASSWORD_SET = 'dual_password_set', '已执行RETAIN'
    SHADOW_ACCOUNT_CREATED = 'shadow_account_created', '影子账号已建'
    APP_SWITCHED = 'app_switched', '应用已切换'
    COMMITTED = 'committed', '轮换完成'
    SWITCH_TIMEOUT = 'switch_timeout', '应用未切换'
    LOCAL_SYNC_FAILED = 'local_sync_failed', '本地同步失败'
    ROLLBACK = 'rollback', '已回滚'


class TriggerType(models.TextChoices):
    CRON = 'cron', '定时触发'
    MANUAL = 'manual', '手动触发'
    FORCE = 'force', '强制触发'


class AccessType(models.TextChoices):
    API = 'api', 'API调用'
    VIEW = 'view', '人工查看'
    ROTATE = 'rotate', '轮换操作'


class AccessResult(models.TextChoices):
    SUCCESS = 'success', '成功'
    DENIED = 'denied', '拒绝'
    ERROR = 'error', '异常'