"""项目骨架：应用注册、中间件、模板、时区、静态文件。

这里只放"和运行环境无关"的 Django 配置；密钥、数据库、Celery、轮换策略、
日志分别在自己的模块里，由 __init__.py 汇总。
"""

import os
from pathlib import Path

# 项目根目录：ops_sql_instance/settings/base.py -> 上三级
BASE_DIR = Path(__file__).resolve().parent.parent.parent

# 生产必须显式设置 DJANGO_DEBUG=0；默认 1 只服务于本地开发
DEBUG = os.getenv("DJANGO_DEBUG", "1").strip().lower() in ("1", "true", "yes", "on")

ALLOWED_HOSTS = [
    h.strip()
    for h in os.getenv("ALLOWED_HOSTS", "127.0.0.1,localhost,192.168.56.101").split(",")
    if h.strip()
]

if os.getenv("CSRF_TRUSTED_ORIGINS"):
    CSRF_TRUSTED_ORIGINS = [
        o.strip() for o in os.getenv("CSRF_TRUSTED_ORIGINS").split(",") if o.strip()
    ]

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'rest_framework',
    # ops 是无模型的「基础设施 app」：只放 Celery 应用、耗时中间件与管理命令。
    'ops',
    'common',
    # 鉴权简化为只保留 Django 后台账号（auth_user）
    'ops_department',
    'ops_cluster',
    'ops_db_instance',
    'ops_instance_credential',
    'ops_password_rotate_log',
    'ops_instance_probe_log',
    'ops_daily_instance_stat',
    'ops_request_cost_log',
    'ops_secret_access_log',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'ops.request_cost_middleware.APITimingMiddleware',  # 统计耗时中间件
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'ops_sql_instance.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'ops_sql_instance.wsgi.application'

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

LANGUAGE_CODE = 'en-us'

# 题面「每天 00:00」按本地时间统计，UTC 会整体偏 8 小时；
# USE_TZ=True 表示库里仍存 UTC，展示与 crontab 走东八区。
TIME_ZONE = os.getenv('TIME_ZONE', 'Asia/Shanghai')
USE_I18N = True
USE_TZ = True

STATIC_URL = 'static/'

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'
