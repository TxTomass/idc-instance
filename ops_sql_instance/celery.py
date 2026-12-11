"""Celery 应用实例。

没有这个文件，`ops/celery.py` 里的 `@shared_task` 就是悬空的（无处注册），
`celery -A ops_sql_instance worker` 也无从启动。六条周期任务的调度全部依赖它
（唯一事实源是 settings/celery.py 的 CELERY_BEAT_SCHEDULE，改动后请同步 docs/api.md 的任务表）：

- `ops_instance_credential.task.scheduled_password_rotation`          每分钟扫描到期凭证（哈希错峰到 120 分钟窗口）
- `ops_instance_credential.task.scheduled_expire_pending_rotations`   每 10 分钟收尾超时轮换 + 卡死巡检
- `ops_instance_credential.task.scheduled_discard_old_passwords`      每 10 分钟回收过保留期的旧口令
- `ops_instance_credential.task.scheduled_rotation_coverage_audit`    每天 08:00 巡检轮换覆盖（无自动轮换凭证的实例）
- `ops_daily_instance_stat.tasks.aggregate_daily_instance_stat`       每天 00:00 统计实例数量
- `ops_instance_probe_log.tasks.probe_all_instances`                  每 5 分钟主动探测全部实例
"""

import os

from celery import Celery

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "ops_sql_instance.settings")

app = Celery("ops_sql_instance")

# 所有 CELERY_ 前缀的配置都从 Django settings 读取，避免配置分散在两处
app.config_from_object("django.conf:settings", namespace="CELERY")

# 自动发现各 app 下的 tasks.py / task.py
app.autodiscover_tasks()


@app.task(bind=True, ignore_result=True)
def debug_task(self):
    print(f"Request: {self.request!r}")
