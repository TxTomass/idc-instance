from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.filters import SearchFilter
from rest_framework.permissions import IsAdminUser
from rest_framework.response import Response

from common.filters import NameFilterBackend
from ops_instance_credential.service import confirm_app_switched
from ops_password_rotate_log.models import OpsPasswordRotateLogModel
from ops_password_rotate_log.serializer import OpsPasswordRotateLogModelSerializer


class OpsPasswordRotateLogViewSet(viewsets.ReadOnlyModelViewSet):
    """
    密码轮换审计日志：/api/password-rotate-logs/

    审计表只允许系统写入，接口层只开放 list / retrieve：
    PUT / PATCH / DELETE 均返回 405，避免轮换记录被改写或抹掉。
    需要纠错时由系统追加一条新的轮换日志，而不是改历史。

    额外管理端点：POST /api/password-rotate-logs/{id}/confirm_app_switched/
    外部确认应用已切换，用于影子账号提交与双密码 DISCARD OLD PASSWORD。
    """

    queryset = OpsPasswordRotateLogModel.objects.all().select_related(
        "credential", "credential__instance"
    )
    serializer_class = OpsPasswordRotateLogModelSerializer
    filter_backends = [NameFilterBackend, SearchFilter]
    search_fields = ["db_username", "operator", "error_msg", "shadow_username"]

    @action(
        detail=True,
        methods=["post"],
        url_path="confirm_app_switched",
        permission_classes=[IsAdminUser],
    )
    def confirm_app_switched(self, request, pk=None):
        log = self.get_object()
        client_ip = request.META.get("REMOTE_ADDR") or None
        ok, updated, message = confirm_app_switched(
            log.pk,
            operator=getattr(request.user, "username", "")[:32],
            client_ip=client_ip,
        )
        if not ok:
            return Response({"detail": message}, status=status.HTTP_400_BAD_REQUEST)
        return Response(OpsPasswordRotateLogModelSerializer(updated).data)
