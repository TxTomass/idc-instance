from common.viewsets import SoftDeleteModelViewSet
from ops_cluster.models import OpsClusterModel
from ops_cluster.serializer import OpsClusterModelSerializer


class OpsClusterViewSet(SoftDeleteModelViewSet):
    """集群 CRUD：/api/clusters/"""

    queryset = OpsClusterModel.objects.all().select_related("department")
    serializer_class = OpsClusterModelSerializer
    search_fields = ["name", "db_type", "department__name"]
