from datetime import datetime

from rest_framework import status
from rest_framework.decorators import action
from rest_framework.response import Response

from common.viewsets import SoftDeleteModelViewSet
from ops_daily_instance_stat.models import (
    OpsDailyClusterInstancesStatModel,
    OpsDailyInstancesStatModel,
)
from ops_daily_instance_stat.serializer import (
    OpsDailyClusterInstancesStatSerializer,
    OpsDailyInstancesStatSerializer,
)
from ops_daily_instance_stat.service import (
    run_daily_cluster_stat,
    run_daily_department_stat,
)


def _parse_stat_date(request):
    """从请求体取可选 stat_date（YYYY-MM-DD）；缺省由服务层统计昨天。"""
    raw = request.data.get("stat_date")
    if not raw:
        return None, None
    try:
        return datetime.strptime(str(raw), "%Y-%m-%d").date(), None
    except (TypeError, ValueError):
        return None, "stat_date 格式应为 YYYY-MM-DD"


class _TriggerMixin:
    trigger_func = None

    @action(detail=False, methods=["post"], url_path="trigger")
    def trigger(self, request):
        stat_date, err = _parse_stat_date(request)
        if err:
            return Response({"detail": err}, status=status.HTTP_400_BAD_REQUEST)
        result = self.trigger_func(stat_date)
        return Response(result, status=status.HTTP_200_OK)


class OpsDailyInstancesStatViewSet(_TriggerMixin, SoftDeleteModelViewSet):
    """
        每日实例数量统计（部门维度）：/api/daily-stats/
            POST /api/daily-stats/trigger/ 手动补跑部门维度（body 可选 {"stat_date": "2026-12-10"}）。
    """
    queryset = (
        OpsDailyInstancesStatModel.objects.select_related("department")
        .all()
        .prefetch_related("instance_links")
    )
    serializer_class = OpsDailyInstancesStatSerializer
    search_fields = ["stat_date", "department__name"]
    trigger_func = staticmethod(run_daily_department_stat)


class OpsDailyClusterInstancesStatViewSet(_TriggerMixin, SoftDeleteModelViewSet):
    """
        每日实例数量统计（集群维度）：/api/daily-cluster-stats/
            POST /api/daily-cluster-stats/trigger/ 手动补跑集群维度（body 可选 {"stat_date": "..."}）。
    """
    queryset = (
        OpsDailyClusterInstancesStatModel.objects.select_related("cluster")
        .all()
        .prefetch_related("instance_links")
    )
    serializer_class = OpsDailyClusterInstancesStatSerializer
    search_fields = ["stat_date", "cluster__name"]
    trigger_func = staticmethod(run_daily_cluster_stat)
