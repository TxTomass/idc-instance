from rest_framework import serializers

from common.models.bussiness_models import AccessResult, AccessType
from ops_instance_credential.models import OpsInstanceCredentialModel
from ops_secret_access_log.models import SecretAccessLogModel


class SecretAccessLogModelSerializer(serializers.ModelSerializer):
    """凭证访问审计：只读展示为主，创建时校验访问类型与结果取值。"""

    credential = serializers.PrimaryKeyRelatedField(
        queryset=OpsInstanceCredentialModel.objects.all(), required=True
    )
    credential_label = serializers.SerializerMethodField()
    access_type_display = serializers.CharField(
        source="get_access_type_display", read_only=True
    )
    result_display = serializers.CharField(source="get_result_display", read_only=True)

    class Meta:
        model = SecretAccessLogModel
        fields = [
            "id",
            "credential",
            "credential_label",
            "accessor",
            "access_type",
            "access_type_display",
            "client_ip",
            "result",
            "result_display",
            "deny_reason",
            "created_at",
            "created_by",
            "updated_at",
            "updated_by",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def get_credential_label(self, obj):
        return str(obj.credential) if obj.credential_id else None

    def validate_access_type(self, value):
        if value not in AccessType.values:
            raise serializers.ValidationError("非法的访问类型")
        return value

    def validate_result(self, value):
        if value not in AccessResult.values:
            raise serializers.ValidationError("非法的访问结果")
        return value

    def validate(self, attrs):
        # 拒绝访问时必须说明原因，便于审计追溯
        result = attrs.get("result", getattr(self.instance, "result", AccessResult.SUCCESS))
        deny_reason = attrs.get("deny_reason", getattr(self.instance, "deny_reason", ""))
        if result == AccessResult.DENIED and not deny_reason:
            raise serializers.ValidationError(
                {"deny_reason": "result=denied 时必须填写拒绝原因"}
            )
        return attrs
