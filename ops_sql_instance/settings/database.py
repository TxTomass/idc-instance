"""业务库连接。

默认 MySQL（数据已从 SQLite 迁入）；DB_ENGINE=sqlite 仅用于离线调试。
"""

import os

from .base import BASE_DIR

if os.getenv('DB_ENGINE', 'mysql') == 'mysql':
    # PyMySQL 是纯 Python 驱动，容器内不需要 gcc 编译 mysqlclient
    import pymysql

    pymysql.install_as_MySQLdb()

    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.mysql',
            'NAME': os.getenv('MYSQL_DATABASE', 'ops_sql'),
            'USER': os.getenv('MYSQL_USER', 'ops'),
            'PASSWORD': os.getenv('MYSQL_PASSWORD', ''),
            'HOST': os.getenv('MYSQL_HOST', '127.0.0.1'),
            'PORT': os.getenv('MYSQL_PORT', '3306'),
            # 中文与 emoji 一律 utf8mb4；strict 模式让截断直接报错，避免静默丢数据
            'OPTIONS': {
                'charset': 'utf8mb4',
                'init_command': "SET sql_mode='STRICT_TRANS_TABLES'",
            },
            'CONN_MAX_AGE': 60,
            'CONN_HEALTH_CHECKS': True,
        }
    }
else:
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': os.getenv('DB_SQLITE_PATH', BASE_DIR / 'db.sqlite3'),
            # 并发写（web + worker 同库）时等锁而不是立刻 database is locked
            'OPTIONS': {'timeout': 20},
        }
    }
