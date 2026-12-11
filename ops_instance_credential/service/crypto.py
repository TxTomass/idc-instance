"""凭证模块的加密入口。

实现在 common.security.crypto（多 app 共用，且不允许 common 反向依赖业务 app），
这里只做转出，让本模块内的代码统一从 service 层取能力。
"""

from common.security.crypto import (  # noqa: F401
    CURRENT_KEY_VERSION,
    DecryptError,
    current_key_version,
    decrypt_bytes,
    encode_for_storage,
    encrypt_bytes,
    generate_strong_password,
    looks_encrypted,
    sha256_hex,
)

__all__ = [
    "CURRENT_KEY_VERSION",
    "DecryptError",
    "current_key_version",
    "decrypt_bytes",
    "encode_for_storage",
    "encrypt_bytes",
    "generate_strong_password",
    "looks_encrypted",
    "sha256_hex",
]
