from rest_framework import serializers

from common.models.bussiness_models import AccountType, RotateMode, RotateStatus
from common.serializers import EncodedBinaryField, KeyVersionSyncMixin
from ops_db_instance.models import OpsDbInstanceModel
from ops_instance_credential.models import OpsInstanceCredentialModel


class OpsInstanceCredentialModelSerializer(KeyVersionSyncMixin, serializers.ModelSerializer):
    """实例凭证"""

    # 写入 password_enc 时同步 key_version，解密按行内版本选密钥
    encrypted_fields = {"password_enc": "key_version"}

    instance = serializers.PrimaryKeyRelatedField(
        queryset=OpsDbInstanceModel.objects.all(), required=False, allow_null=True
    )
    password_enc = EncodedBinaryField()
    has_password = serializers.SerializerMethodField()
    instance_label = serializers.SerializerMethodField()
    account_type_display = serializers.CharField(
        source="get_account_type_display", read_only=True
    )
    rotate_mode_display = serializers.CharField(
        source="get_rotate_mode_display", read_only=True
    )
    rotate_status_display = serializers.CharField(
        source="get_rotate_status_display", read_only=True
    )

    class Meta:
        model = OpsInstanceCredentialModel
        fields = [
            "id",
            "instance",
            "instance_label",
            "db_username",
            "password_enc",
            "has_password",
            "key_version",
            "account_type",
            "account_type_display",
            "auto_rotate",
            "rotate_mode",
            "rotate_mode_display",
            "rotate_cycle_hours",
            "last_rotate_at",
            "next_rotate_at",
            "rotate_count",
            "rotate_status",
            "rotate_status_display",
            "description",
            "created_at",
            "created_by",
            "updated_at",
            "updated_by",
        ]
        read_only_fields = [
            "id",
            "rotate_count",
            "last_rotate_at",
            "created_at",
            "updated_at",
        ]

    def get_has_password(self, obj):
        return bool(obj.password_enc)

    def get_instance_label(self, obj):
        return str(obj.instance) if obj.instance_id else None

    def validate_rotate_status(self, value):
        if value not in RotateStatus.values:
            raise serializers.ValidationError("非法的轮换状态")
        return value

    def validate_account_type(self, value):
        if value not in AccountType.values:
            raise serializers.ValidationError("非法的账号类型")
        return value

    def validate_rotate_mode(self, value):
        if value not in RotateMode.values:
            raise serializers.ValidationError("非法的轮换模式")
        return value
