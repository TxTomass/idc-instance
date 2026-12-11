from rest_framework import serializers

from common.models.bussiness_models import RotateLogStatus, TriggerType
from common.serializers import EncodedBinaryField
from ops_instance_credential.models import OpsInstanceCredentialModel
from ops_password_rotate_log.models import OpsPasswordRotateLogModel


class OpsPasswordRotateLogModelSerializer(serializers.ModelSerializer):
    """密码轮换审计日志：密码快照只写不回显，instance/db_username 可从凭证自动推导。"""

    credential = serializers.PrimaryKeyRelatedField(
        queryset=OpsInstanceCredentialModel.objects.all(), required=False, allow_null=True
    )
    old_password_enc = EncodedBinaryField()
    new_password_enc = EncodedBinaryField()
    credential_label = serializers.SerializerMethodField()
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    trigger_type_display = serializers.CharField(
        source="get_trigger_type_display", read_only=True
    )

    class Meta:
        model = OpsPasswordRotateLogModel
        fields = [
            "id",
            "credential",
            "credential_label",
            "instance",
            "db_username",
            "shadow_username",
            "old_password_enc",
            "new_password_enc",
            "old_password_hash",
            "new_password_hash",
            "status",
            "status_display",
            "trigger_type",
            "trigger_type_display",
            "operator",
            "error_msg",
            "retry_count",
            "started_at",
            "finished_at",
            "rollback_at",
            "rollback_by",
            "rollback_reason",
            "created_at",
            "created_by",
            "updated_at",
            "updated_by",
        ]
        read_only_fields = [
            "id",
            "old_password_hash",
            "new_password_hash",
            "created_at",
            "updated_at",
        ]
        extra_kwargs = {
            # 允许不传，由 credential 派生（模型 save() 也会兜底）
            "instance": {"required": False},
            "db_username": {"required": False, "allow_blank": True},
        }

    def get_credential_label(self, obj):
        return str(obj.credential) if obj.credential_id else None

    def validate_status(self, value):
        if value not in RotateLogStatus.values:
            raise serializers.ValidationError("非法的轮换状态")
        return value

    def validate_trigger_type(self, value):
        if value not in TriggerType.values:
            raise serializers.ValidationError("非法的触发方式")
        return value

    def validate(self, attrs):
        credential = attrs.get("credential") or getattr(self.instance, "credential", None)
        instance = attrs.get("instance")
        db_username = attrs.get("db_username")

        # 从凭证补齐冗余字段，保证非空约束不被踩穿
        if credential is not None:
            if instance is None:
                attrs["instance"] = credential.instance_id
                instance = credential.instance_id
            if not db_username:
                attrs["db_username"] = credential.db_username
                db_username = credential.db_username

        if instance is None:
            raise serializers.ValidationError(
                {"instance": "instance 与 credential 至少提供一个（凭证需已绑定实例）"}
            )
        if not db_username:
            raise serializers.ValidationError(
                {"db_username": "db_username 不能为空，或改用 credential 自动推导"}
            )
        return attrs
