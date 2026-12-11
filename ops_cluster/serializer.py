from rest_framework import serializers

from ops_cluster.models import OpsClusterModel
from ops_department.models import OpsDepartmentModel


class OpsClusterModelSerializer(serializers.ModelSerializer):
    """集群：归属部门可空，读取时附带部门名称。"""

    department = serializers.PrimaryKeyRelatedField(
        queryset=OpsDepartmentModel.objects.all(), required=False, allow_null=True
    )
    department_name = serializers.CharField(
        source="department.name", read_only=True, default=None
    )

    class Meta:
        model = OpsClusterModel
        fields = [
            "id",
            "name",
            "db_type",
            "db_version",
            "department",
            "department_name",
            "description",
            "created_at",
            "created_by",
            "updated_at",
            "updated_by",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]
