from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.response import Response

from common.models.bussiness_models import InstanceStatus
from common.viewsets import SoftDeleteModelViewSet
from ops_db_instance.models import OpsDbInstanceModel
from ops_instance_probe_log.models import OpsInstanceProbeLogModel
from ops_instance_probe_log.serializer import (
    OpsInstanceProbeLogModelSerializer,
    ProbeRequestSerializer,
)
from ops_instance_probe_log.service import tcp_probe


class OpsInstanceProbeLogViewSet(SoftDeleteModelViewSet):
    """TCP 探测记录 CRUD：/api/probe-logs/
        另提供探测动作：POST /api/probe-logs/probe/，对指定实例发起一次 TCP 连接探测。
    """

    queryset = OpsInstanceProbeLogModel.objects.all().select_related("instance")
    serializer_class = OpsInstanceProbeLogModelSerializer
    search_fields = ["instance__host", "instance__description", "error_code", "error_msg"]

    @action(detail=False, methods=["post"], url_path="probe")
    def probe(self, request):
        """探测某实例的 TCP 端口是否可达，并记录一条探测日志。

        请求体：{"instance": 1, "timeout": 3}
        响应：新建的探测记录（is_reachable / latency_ms / error_code / error_msg）。
        """
        serializer = ProbeRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        instance = serializer.validated_data["instance"]
        timeout = serializer.validated_data["timeout"]

        result = tcp_probe(instance.host, instance.port, timeout)

        operator = getattr(request.user, "username", "") or ""
        log = OpsInstanceProbeLogModel.objects.create(
            instance=instance, created_by=operator, **result
        )

        # 回写实例的最近探测状态，列表页无需再看日志表
        OpsDbInstanceModel.objects.filter(pk=instance.pk).update(
            last_probe_at=result["probe_time"],
            last_probe_result=result["is_reachable"],
            status=(
                InstanceStatus.ONLINE
                if result["is_reachable"]
                else InstanceStatus.OFFLINE
            ),
            updated_at=timezone.now(),
        )

        return Response(
            OpsInstanceProbeLogModelSerializer(log).data,
            status=status.HTTP_201_CREATED,
        )
