"""项目包初始化。

这一行是 Celery 生效的关键：Django 启动时先导入本模块，`shared_task` 才会
绑定到真正的 app 上；漏掉它，所有 `@shared_task` 都会退化成普通函数，
`.delay()` 悄悄变成同步调用（不报错，所以极难发现）。
"""

from .celery import app as celery_app

__all__ = ("celery_app",)
