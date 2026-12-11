from common.viewsets import SoftDeleteModelViewSet
from ops_db_instance.models import OpsDbInstanceModel
from ops_db_instance.serializer import OpsDbInstanceModelSerializer


class OpsDbInstanceViewSet(SoftDeleteModelViewSet):
    """
        数据库实例 CRUD：/api/db-instances/
        host+port 唯一；继承 ProBaseModel，destroy 为软删。
    """

    queryset = OpsDbInstanceModel.objects.all().select_related("cluster", "department")
    serializer_class = OpsDbInstanceModelSerializer
    search_fields = ["host", "description", "cluster__name", "department__name"]

    def perform_create(self, serializer):
        """同一 host:port 之前被软删过时，复活原记录而不是撞唯一约束。

        复活保留原实例的历史关联（探测日志、凭证、轮换记录），
        对外表现为「删掉后再加回来」；真正的新实例仍走 serializer.save()。
        """
        data = dict(serializer.validated_data)
        host = data.get("host")
        port = data.get("port", 3306)

        ghost = None
        if host:
            ghost = OpsDbInstanceModel.objects.filter(
                host=host, port=port, is_deleted=True
            ).first()
        if ghost is None:
            serializer.save()
            return

        for field, value in data.items():
            setattr(ghost, field, value)
        ghost.is_deleted = False
        ghost.deleted_at = None
        ghost.deleted_by = ""
        ghost.updated_by = (
            data.get("updated_by")
            or getattr(self.request.user, "username", "")
            or ""
        )[:100]
        ghost.save()
        serializer.instance = ghost
