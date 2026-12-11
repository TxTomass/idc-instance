"""敏感字段加密 + 强随机口令生成。

算法：AES-256-GCM（AEAD），密文自带完整性校验，被篡改会抛 InvalidTag 而不是返回脏数据。

密钥分两代，按行内 key_version 选择：

- v2（当前）：独立主密钥 FIELD_ENCRYPTION_KEY，32 字节 urlsafe base64，
  由环境变量 / KMS / Docker secret 注入，与 Django 的 SECRET_KEY 完全解耦。
  轮换它必须先重加密存量密文（manage.py reencrypt_secrets），否则旧密文解不开。
- v1（历史）：旧实现用 PBKDF2(SECRET_KEY, 固定盐) 派生。只在迁移期用
  LEGACY_SECRET_KEY 解密，重加密完成后可以删掉该环境变量。

密文格式（顺序存储，均为 bytes，直接写入 BinaryField）：

    | magic(5B) | nonce(12B) | ciphertext + tag |
    | "OPSE1"   | 随机数      | AES-GCM 输出      |

magic 用于识别密文与「改造前遗留的明文」，nonce 每次加密随机生成，所以同一明文
两次加密结果不同。AAD 固定为本模块的用途标识，防止密文被跨字段挪用。

**AAD 与盐一旦上线就不能改**，否则存量密文全部解不开。
"""

import base64
import hashlib
import logging
import secrets

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from django.conf import settings

logger = logging.getLogger(__name__)

# 密文头：既是格式版本标记，也用于区分明文
MAGIC = b"OPSE1"
NONCE_SIZE = 12  # AES-GCM 推荐 96 bit
TAG_SIZE = 16  # GCM 认证标签长度，密文末尾自带
AAD = b"ops_sql_exporter.instance_credential"

# 当前写入使用的密钥版本；1 为旧算法，仅保留解密兼容
CURRENT_KEY_VERSION = 2
LEGACY_KEY_VERSION = 1

# v1 派生盐：写死在代码里，保证历史密文可解；v2 不再使用
LEGACY_SALT = b"ops_sql_exporter::instance_credential::v1"
PBKDF2_ITERATIONS = 200_000

# (version, 原始密钥材料) -> 32 字节 key；PBKDF2 很贵，必须缓存
_key_cache = {}


class DecryptError(Exception):
    """密文无法解密：密钥不匹配、未配置，或数据已被篡改。"""


def generate_strong_password(length=32):
    """生成 URL-safe 强随机口令（secrets 底层为 os.urandom，非伪随机）。"""
    return secrets.token_urlsafe(length)


def current_key_version():
    """当前写入使用的密钥版本，供序列化器同步到模型字段。"""
    return CURRENT_KEY_VERSION


def get_key(key_version=None):
    """按 key_version 取 32 字节密钥。"""
    version = CURRENT_KEY_VERSION if key_version is None else int(key_version)
    if version == CURRENT_KEY_VERSION:
        return _field_key()
    if version == LEGACY_KEY_VERSION:
        return _legacy_key()
    raise DecryptError(f"未知的密钥版本: {version}")


def _field_key():
    """v2：独立主密钥，urlsafe base64 编码的 32 字节。"""
    raw = (getattr(settings, "FIELD_ENCRYPTION_KEY", "") or "").strip()
    if not raw:
        raise DecryptError("FIELD_ENCRYPTION_KEY 未配置")

    cached = _key_cache.get((CURRENT_KEY_VERSION, raw))
    if cached is not None:
        return cached

    try:
        raw = raw + "=" * (-len(raw) % 4)  # 兼容省略 padding 的写法
        key = base64.urlsafe_b64decode(raw.encode("ascii"))
    except (ValueError, TypeError) as exc:
        raise DecryptError("FIELD_ENCRYPTION_KEY 不是合法的 urlsafe base64") from exc
    if len(key) != 32:
        raise DecryptError(
            f"FIELD_ENCRYPTION_KEY 解码后应为 32 字节，实际 {len(key)} 字节"
        )

    _key_cache[(CURRENT_KEY_VERSION, raw)] = key
    return key


def _legacy_key():
    """v1：旧实现用 SECRET_KEY 派生，迁移期靠 LEGACY_SECRET_KEY 兜底解密。"""
    secret = (getattr(settings, "LEGACY_SECRET_KEY", "") or "").strip()
    if not secret:
        raise DecryptError(
            "缺少 LEGACY_SECRET_KEY，无法解密 v1 历史密文；"
            "请配置该环境变量后执行 python manage.py reencrypt_secrets"
        )

    cached = _key_cache.get((LEGACY_KEY_VERSION, secret))
    if cached is not None:
        return cached

    key = hashlib.pbkdf2_hmac(
        "sha256",
        secret.encode("utf-8"),
        LEGACY_SALT,
        PBKDF2_ITERATIONS,
        dklen=32,
    )
    _key_cache[(LEGACY_KEY_VERSION, secret)] = key
    return key


def encrypt_bytes(plain, key_version=None):
    """明文 -> 密文（bytes）。空值返回 b''，保持“未设置密码”的语义。"""
    if plain is None or plain == "":
        return b""
    if isinstance(plain, bytes):
        plain = plain.decode("utf-8", errors="replace")
    nonce = secrets.token_bytes(NONCE_SIZE)
    ciphertext = AESGCM(get_key(key_version)).encrypt(nonce, plain.encode("utf-8"), AAD)
    return MAGIC + nonce + ciphertext


def decrypt_bytes(cipher, key_version=None):
    """密文 -> 明文。未加密的历史明文按原值返回，便于平滑迁移。"""
    if not cipher:
        return ""
    blob = cipher.encode("utf-8") if isinstance(cipher, str) else bytes(cipher)
    if not looks_encrypted(blob):
        logger.warning("检测到未加密的历史明文数据，已按原值返回")
        return blob.decode("utf-8", errors="replace")

    nonce = blob[len(MAGIC):len(MAGIC) + NONCE_SIZE]
    body = blob[len(MAGIC) + NONCE_SIZE:]
    try:
        return AESGCM(get_key(key_version)).decrypt(nonce, body, AAD).decode("utf-8")
    except InvalidTag as exc:
        raise DecryptError("密文校验失败：密钥不匹配或数据已被篡改") from exc


def looks_encrypted(value):
    """判断一段内容是否为当前格式的密文。"""
    if not value:
        return False
    blob = value.encode("utf-8") if isinstance(value, str) else bytes(value)
    return blob.startswith(MAGIC)


def sha256_hex(text):
    """口令指纹：日志里用哈希标记新旧口令，绝不存明文。"""
    if not text:
        return ""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def encode_for_storage(value):
    """兼容旧 EncodedBinaryField 的入参约定：base64 优先，非法则按明文处理。"""
    if not value:
        return b""
    plain = value
    try:
        decoded = base64.b64decode(value, validate=True)
    except Exception:
        decoded = None
    if decoded is not None:
        try:
            plain = decoded.decode("utf-8")
        except UnicodeDecodeError:
            plain = value
    return encrypt_bytes(plain)
