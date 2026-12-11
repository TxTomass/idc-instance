"""Celery：broker / backend、队列路由、beat 调度。"""

import os

from .base import TIME_ZONE

# beat 调度表达式。Celery 未安装时降级为普通 dict，
# 保证 Web 进程不会因为缺一个调度库就起不来（中间件已做同样降级）。
try:
    from celery.schedules import crontab
except ImportError:  # pragma: no cover

    def crontab(**kwargs):
        return kwargs


# 键名全部带 CELERY_ 前缀，配合 celery.py 里的 namespace="CELERY" 自动映射，
# 这样 broker/backend 只需配一处。
CELERY_BROKER_URL = os.getenv("CELERY_BROKER_URL", "redis://127.0.0.1:6379/0")
CELERY_RESULT_BACKEND = os.getenv("CELERY_RESULT_BACKEND", "redis://127.0.0.1:6379/1")

# 题面「每天 00:00」是东八区时间；必须关掉 UTC，否则 beat 会在北京时间 08:00 触发
CELERY_TIMEZONE = TIME_ZONE
CELERY_ENABLE_UTC = False

# broker 连不上时必须快速失败：默认会重试 20 次 × 1 秒，
# 本地没起 Redis 时会让「投递指标」这种旁路操作白白卡住 20 秒。
CELERY_BROKER_CONNECTION_TIMEOUT = 2
CELERY_BROKER_CONNECTION_MAX_RETRIES = 0
CELERY_BROKER_CONNECTION_RETRY_ON_STARTUP = False
CELERY_TASK_PUBLISH_RETRY = False

CELERY_TASK_TRACK_STARTED = True
CELERY_TASK_TIME_LIMIT = 300
CELERY_TASK_SOFT_TIME_LIMIT = 240
CELERY_TASK_ACKS_LATE = True
CELERY_WORKER_PREFETCH_MULTIPLIER = 1
CELERY_TASK_DEFAULT_QUEUE = "default"
CELERY_TASK_ROUTES = {
    # 探测是慢 I/O，单独队列，避免把轮换/统计饿死
    "ops_instance_probe_log.tasks.*": {"queue": "probe"},
    "ops_instance_credential.task.*": {"queue": "default"},
    "ops_daily_instance_stat.tasks.*": {"queue": "default"},
    "ops.celery.*": {"queue": "default"},
}

CELERY_BEAT_SCHEDULE = {
    # 每 1 分钟扫一次「到期」凭证。频率提高是为了配合哈希错峰：
    # 到期判定仍按 next_rotate_at，但每个凭证只在「自己的槽位」那一分钟被执行，
    # 于是同一时刻到期的 N 个凭证会被摊到 ROTATE_JITTER_WINDOW_MINUTES 窗口内。
    # 例：1000 个同时到期 + 120 分钟窗口 -> 每分钟约 8 个。
    "rotate-due-passwords": {
        "task": "ops_instance_credential.task.scheduled_password_rotation",
        "schedule": crontab(minute="*"),
        "options": {"queue": "default", "expires": 120},
    },
    # 每天 00:00 统计实例数量（默认统计前一天）。
    "daily-instance-stat": {
        "task": "ops_daily_instance_stat.tasks.aggregate_daily_instance_stat",
        "schedule": crontab(minute=0, hour=0),
        "options": {"queue": "default", "expires": 7200},
    },
    # 每 5 分钟主动探测全部实例
    "probe-all-instances": {
        "task": "ops_instance_probe_log.tasks.probe_all_instances",
        "schedule": crontab(minute="*/5"),
        "options": {"queue": "probe", "expires": 240},
    },
    # 每 10 分钟收尾超时的待确认轮换（影子账号回滚 / 双密码自动提交）
    "expire-pending-rotations": {
        "task": "ops_instance_credential.task.scheduled_expire_pending_rotations",
        "schedule": crontab(minute="*/10"),
        "options": {"queue": "default", "expires": 480},
    },
    # 每 10 分钟回收过了保留期（默认 12h）的旧口令
    "discard-old-passwords": {
        "task": "ops_instance_credential.task.scheduled_discard_old_passwords",
        "schedule": crontab(minute="5,15,25,35,45,55"),
        "options": {"queue": "default", "expires": 480},
    },
    # 每天 08:00 巡检轮换覆盖：找出没有任何 auto_rotate=True 凭证的实例，
    # 以及绑定到已删除实例的孤立凭证，写 ERROR 日志告警。
    "rotation-coverage-audit": {
        "task": "ops_instance_credential.task.scheduled_rotation_coverage_audit",
        "schedule": crontab(minute=0, hour=8),
        "options": {"queue": "default", "expires": 3600},
    },
}

# worker 里把任务执行日志打到控制台，容器日志可直接看
CELERY_WORKER_HIJACK_ROOT_LOGGER = False
CELERY_WORKER_LOG_FORMAT = "[%(asctime)s: %(levelname)s/%(processName)s] %(message)s"
