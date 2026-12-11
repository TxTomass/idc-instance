from django.contrib.auth import get_user_model
from rest_framework import serializers

from ops_department.models import OpsDepartmentModel


class OpsDepartmentModelSerializer(serializers.ModelSerializer):
    """部门：负责人是 Django 后台账号外键，读取时附带账号名便于展示。"""

    leader = serializers.PrimaryKeyRelatedField(
        queryset=get_user_model().objects.all(), required=True, allow_null=True
    )
    leader_name = serializers.CharField(source="leader.username", read_only=True, default=None)

    class Meta:
        model = OpsDepartmentModel
        fields = [
            "id",
            "dept_code",
            "name",
            "leader",
            "leader_name",
            "sort_order",
            "description",
            "is_deleted",
            "deleted_at",
            "deleted_by",
            "created_at",
            "created_by",
            "updated_at",
            "updated_by",
        ]
        # 软删字段只由删除接口驱动，不接受直接写入
        read_only_fields = [
            "id",
            "is_deleted",
            "deleted_at",
            "deleted_by",
            "created_at",
            "updated_at",
        ]
