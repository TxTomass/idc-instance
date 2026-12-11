from rest_framework import serializers

from ops.request_cost_middleware import get_slow_threshold_ms
from ops_request_cost_log.models import OpsRequestCostLogModel


class OpsRequestCostLogModelSerializer(serializers.ModelSerializer):
    """
        请求耗时日志：request 唯一；is_slow 是服务端按 duration_ms 与阈值算出来的结果。
    """

    class Meta:
        model = OpsRequestCostLogModel
        fields = [
            "id",
            "request",
            "method",
            "path",
            "route_key",
            "client_ip",
            "user",
            "status_code",
            "duration_ms",
            "cost_bucket",
            "is_slow",
            "slow_threshold_ms",
            "sql_count",
            "created_at",
            "created_by",
            "updated_at",
            "updated_by",
        ]
        read_only_fields = [
            "id",
            "created_at",
            "updated_at",
            "is_slow",
            "slow_threshold_ms",
        ]

    def validate(self, attrs):
        if "duration_ms" in attrs:
            threshold = get_slow_threshold_ms()
            attrs["slow_threshold_ms"] = threshold
            attrs["is_slow"] = attrs["duration_ms"] >= threshold
        return attrs
