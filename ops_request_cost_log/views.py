from rest_framework import viewsets
from rest_framework.filters import SearchFilter

from common.filters import NameFilterBackend
from ops_request_cost_log.models import OpsRequestCostLogModel
from ops_request_cost_log.serializer import OpsRequestCostLogModelSerializer


class OpsRequestCostLogViewSet(viewsets.ReadOnlyModelViewSet):
    """请求耗时日志：/api/request-cost-logs/

    指标类数据只由中间件异步写入，接口层只读（list / retrieve）；
    清理靠分区/归档或运维命令，不提供改、删入口。
    """

    queryset = OpsRequestCostLogModel.objects.all().order_by("-id")
    serializer_class = OpsRequestCostLogModelSerializer
    filter_backends = [NameFilterBackend, SearchFilter]
    search_fields = ["request", "path", "method", "client_ip"]
