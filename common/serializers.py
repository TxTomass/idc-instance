"""DRF 字段与序列化器公共件。"""

import base64

from rest_framework import serializers

from common.security.crypto import current_key_version, encrypt_bytes


class EncodedBinaryField(serializers.CharField):
    """
        BinaryField 的 API 表示：只写，写入时加密后落库。

        入参约定（与改造前保持一致，兼容既有调用方）：
        - 合法 base64 串 -> 解码为明文口令；
        - 非法 base64 -> 直接当作明文口令（UTF-8）。

        落库前统一调用 encrypt_bytes() 转为 AES-256-GCM 密文；读取不回显，
        是否已设置由各序列化器的 has_xxx 只读字段提示。
    """

    def __init__(self, **kwargs):
        kwargs.setdefault("write_only", True)
        kwargs.setdefault("required", False)
        kwargs.setdefault("allow_blank", True)
        kwargs.setdefault("style", {"input_type": "password"})
        super().__init__(**kwargs)

    @staticmethod
    def _to_plain(value: str) -> str:
        """还原调用方传入的明文口令。"""
        try:
            decoded = base64.b64decode(value, validate=True)
        except Exception:
            # 不是合法 base64，按原样作为明文口令
            return value
        try:
            return decoded.decode("utf-8")
        except UnicodeDecodeError:
            # 解码后不是文本，说明原始入参本身就是明文口令
            return value

    def to_internal_value(self, data):
        value = super().to_internal_value(data)
        if not value:
            return b""
        return encrypt_bytes(self._to_plain(value))


class KeyVersionSyncMixin:
    """写入密文字段时同步 key_version。

    密文头部记录了格式版本，行内的 key_version 决定解密时选哪把密钥；
    两者必须同一次写入，否则将来换算法会出现“用新密钥解旧密文”。
    """

    # {密文字段: 版本字段}
    encrypted_fields = {}

    def create(self, validated_data):
        self._sync_key_versions(validated_data)
        return super().create(validated_data)

    def update(self, instance, validated_data):
        self._sync_key_versions(validated_data)
        return super().update(instance, validated_data)

    def _sync_key_versions(self, validated_data):
        for cipher_field, version_field in self.encrypted_fields.items():
            if cipher_field in validated_data and version_field:
                validated_data[version_field] = current_key_version()
