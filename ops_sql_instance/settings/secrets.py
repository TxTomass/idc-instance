"""密钥加载：Django 签名密钥与敏感字段主密钥。

两个密钥必须分开，轮换节奏和影响面完全不同：

- DJANGO_SECRET_KEY     —— 会话 / CSRF / 签名；轮换只让登录态失效；
- FIELD_ENCRYPTION_KEY  —— 凭证密码的 AES-256-GCM 主密钥；轮换必须先重加密存量密文。

生产环境：必须由环境变量提供（也可换成 KMS / Vault / Docker secret 注入），
缺失时直接启动失败，避免"用默认密钥悄悄跑起来"。
开发环境：两项可留空，首次启动在 .dev/secrets.json 生成随机密钥并持久化，
保证多进程、容器重启后一致；该目录已写入 .gitignore。
"""

import base64
import json
import os
import secrets
import time
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

from .base import BASE_DIR, DEBUG

_DEV_SECRETS_PATH = Path(
    os.getenv("DJANGO_DEV_SECRETS_FILE", BASE_DIR / ".dev" / "secrets.json")
)


def _load_or_create_dev_secrets():
    """开发环境专用：原子创建 / 读取密钥文件，避免多进程各生成一份。

    容器里 web / worker / beat 会同时启动，必须保证三者拿到同一对密钥；
    因此用 O_CREAT|O_EXCL 抢创建权，抢输的进程退避后重读。
    """
    path = _DEV_SECRETS_PATH
    for _ in range(40):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if data.get("django_secret_key") and data.get("field_encryption_key"):
                return data
        except (OSError, ValueError):
            pass

        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            time.sleep(0.05)  # 另一个进程正在生成，稍后重读
            continue

        data = {
            "django_secret_key": secrets.token_urlsafe(50),
            "field_encryption_key": base64.urlsafe_b64encode(
                secrets.token_bytes(32)
            ).decode("ascii"),
        }
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=2)
        return data

    raise ImproperlyConfigured(
        f"无法读取或创建开发密钥文件 {path}；请检查目录权限，或改用环境变量提供密钥"
    )


SECRET_KEY = os.getenv("DJANGO_SECRET_KEY", "").strip()
FIELD_ENCRYPTION_KEY = os.getenv("FIELD_ENCRYPTION_KEY", "").strip()
# v1 历史密文迁移期专用：旧实现用 SECRET_KEY 派生密钥，重加密完成即可移除
LEGACY_SECRET_KEY = os.getenv("LEGACY_SECRET_KEY", "").strip()

if not SECRET_KEY or not FIELD_ENCRYPTION_KEY:
    if DEBUG:
        _dev_secrets = _load_or_create_dev_secrets()
        SECRET_KEY = SECRET_KEY or _dev_secrets["django_secret_key"]
        FIELD_ENCRYPTION_KEY = (
            FIELD_ENCRYPTION_KEY or _dev_secrets["field_encryption_key"]
        )
    else:
        raise ImproperlyConfigured(
            "DJANGO_DEBUG=0 时必须通过环境变量提供 "
            "DJANGO_SECRET_KEY 与 FIELD_ENCRYPTION_KEY"
        )
