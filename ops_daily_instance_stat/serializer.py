from rest_framework import serializers

from ops_daily_instance_stat.models import (
    OpsDailyClusterInstancesStatModel,
    OpsDailyInstancesStatModel,
)


class OpsDailyInstancesStatSerializer(serializers.ModelSerializer):
    """每日实例数量统计（部门维度）：只读，数字由统计任务生成。

    instance_ids 为本次统计关联的实例 id 列表，可直接反查 ops_db_instance。
    """

    department_name = serializers.CharField(source='department.name', read_only=True)
    instance_ids = serializers.SerializerMethodField()

    class Meta:
        model = OpsDailyInstancesStatModel
        fields = [
            "id",
            "stat_date",
            "department",
            "department_name",
            "instance_total",
            "instance_ids",
            "created_at", "created_by", "updated_at", "updated_by",
        ]
        read_only_fields = fields

    def get_instance_ids(self, obj):
        return list(obj.instance_links.values_list("instance_id", flat=True))


class OpsDailyClusterInstancesStatSerializer(serializers.ModelSerializer):
    """每日实例数量统计（集群维度）：只读，数字由统计任务生成。

    cluster 为空表示「未归类」（实例允许没有集群），此时 cluster_key 固定为 0。
    """

    cluster_name = serializers.SerializerMethodField()
    instance_ids = serializers.SerializerMethodField()

    class Meta:
        model = OpsDailyClusterInstancesStatModel
        fields = [
            "id",
            "stat_date",
            "cluster",
            "cluster_name",
            "cluster_key",
            "instance_total",
            "instance_ids",
            "created_at", "created_by", "updated_at", "updated_by",
        ]
        read_only_fields = fields

    def get_cluster_name(self, obj):
        return obj.cluster.name if obj.cluster_id else "未归类"

    def get_instance_ids(self, obj):
        return list(obj.instance_links.values_list("instance_id", flat=True))
