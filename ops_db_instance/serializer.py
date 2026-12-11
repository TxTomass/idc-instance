from rest_framework import serializers

from common.serializers import EncodedBinaryField, KeyVersionSyncMixin
from ops_cluster.models import OpsClusterModel
from ops_db_instance.models import OpsDbInstanceModel
from ops_department.models import OpsDepartmentModel


class OpsDbInstanceModelSerializer(KeyVersionSyncMixin, serializers.ModelSerializer):
    # 写入 admin_password_enc 时同步 admin_key_version，解密时按行内版本选密钥
    encrypted_fields = {"admin_password_enc": "admin_key_version"}

    cluster = serializers.PrimaryKeyRelatedField(
        queryset=OpsClusterModel.objects.all(), required=False, allow_null=True
    )
    department = serializers.PrimaryKeyRelatedField(
        queryset=OpsDepartmentModel.objects.all(), required=True, allow_null=False
    )
    cluster_name = serializers.CharField(source="cluster.name", read_only=True, default=None)
    department_name = serializers.CharField(
        source="department.name", read_only=True, default=None
    )
    db_role_display = serializers.CharField(source="get_db_role_display", read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    db_type_display = serializers.CharField(source="get_db_type_display", read_only=True)
    admin_password_enc = EncodedBinaryField()
    has_admin_password = serializers.SerializerMethodField()

    class Meta:
        model = OpsDbInstanceModel
        fields = [
            "id",
            "cluster",
            "cluster_name",
            "department",
            "department_name",
            "host",
            "port",
            "db_type",
            "db_type_display",
            "db_role",
            "db_role_display",
            "status",
            "status_display",
            "admin_user",
            "admin_password_enc",
            "has_admin_password",
            "admin_key_version",
            "master_host",
            "master_port",
            "last_probe_at",
            "last_probe_result",
            "description",
            "is_deleted",
            "deleted_at",
            "deleted_by",
            "created_at",
            "created_by",
            "updated_at",
            "updated_by",
        ]
        read_only_fields = [
            "id",
            "is_deleted",
            "deleted_at",
            "deleted_by",
            "created_at",
            "updated_at",
            "admin_key_version",
        ]
        # 唯一性改由 validate() 判断：软删行不应再占用 host:port，
        # 否则"删掉再加回来"会直接 400，永远走不到复活逻辑。
        validators = []

    def validate(self, attrs):
        """host + port 唯一，但只和「未删除」的记录比较。"""
        host = attrs.get("host", getattr(self.instance, "host", None))
        port = attrs.get("port", getattr(self.instance, "port", 3306))
        queryset = OpsDbInstanceModel.objects.filter(
            host=host, port=port, is_deleted=False
        )
        if self.instance is not None:
            queryset = queryset.exclude(pk=self.instance.pk)
        if queryset.exists():
            raise serializers.ValidationError({"host": "该 host:port 已存在"})
        return attrs

    def get_has_admin_password(self, obj):
        return bool(obj.admin_password_enc)
