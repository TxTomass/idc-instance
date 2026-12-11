from rest_framework import serializers

from ops_db_instance.models import OpsDbInstanceModel
from ops_instance_probe_log.models import OpsInstanceProbeLogModel
from ops_instance_probe_log.service import DEFAULT_TIMEOUT, MAX_TIMEOUT


class OpsInstanceProbeLogModelSerializer(serializers.ModelSerializer):
    """TCP 探测记录（明细）：实例删除时随之清理。"""
    instance = serializers.PrimaryKeyRelatedField(
        queryset=OpsDbInstanceModel.objects.all(), required=True, allow_null=False
    )
    instance_label = serializers.SerializerMethodField()

    class Meta:
        model = OpsInstanceProbeLogModel
        fields = [
            "id",
            "instance",
            "instance_label",
            "probe_time",
            "is_reachable",
            "latency_ms",
            "error_code",
            "error_msg",
            "created_at",
            "created_by",
            "updated_at",
            "updated_by",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def get_instance_label(self, obj):
        return str(obj.instance) if obj.instance_id else None


class ProbeRequestSerializer(serializers.Serializer):
    """探测请求：指定实例与超时时间。"""

    instance = serializers.PrimaryKeyRelatedField(
        queryset=OpsDbInstanceModel.objects.filter(is_deleted=False)
    )
    timeout = serializers.FloatField(
        required=False,
        default=DEFAULT_TIMEOUT,
        min_value=0.1,
        max_value=MAX_TIMEOUT,
        help_text=f"连接超时（秒），默认 {DEFAULT_TIMEOUT}，上限 {MAX_TIMEOUT}",
    )
