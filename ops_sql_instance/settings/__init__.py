"""Django settings 聚合入口。

按边界拆分为多个模块，避免单文件越写越大：

- base.py           项目骨架：应用、中间件、模板、时区、静态文件
- secrets.py        密钥加载（Django 签名密钥 / 字段加密主密钥）
- database.py       业务库连接（MySQL / SQLite 兼容开关）
- rest.py           DRF 认证、权限、分页
- observability.py  日志与慢请求阈值
- rotation.py       密码轮换策略开关
- celery.py         Celery broker/backend、队列路由、beat 调度

配置全部由环境变量驱动，不区分 dev/prod 文件；生产靠 DJANGO_DEBUG=0
与显式密钥约束，避免"多一套 settings 就多一份漂移"。
"""

from .base import *  # noqa: F401,F403
from .secrets import *  # noqa: F401,F403
from .database import *  # noqa: F401,F403
from .rest import *  # noqa: F401,F403
from .observability import *  # noqa: F401,F403
from .rotation import *  # noqa: F401,F403
from .celery import *  # noqa: F401,F403
