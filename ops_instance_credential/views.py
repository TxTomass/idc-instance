from rest_framework import status
from rest_framework.decorators import action
from rest_framework.permissions import IsAdminUser
from rest_framework.response import Response

from common.models.bussiness_models import TriggerType
from common.viewsets import SoftDeleteModelViewSet
from ops_instance_credential.models import OpsInstanceCredentialModel
from ops_instance_credential.serializer import OpsInstanceCredentialModelSerializer
from ops_instance_credential.service import rotate_one
from ops_password_rotate_log.serializer import OpsPasswordRotateLogModelSerializer


class OpsInstanceCredentialViewSet(SoftDeleteModelViewSet):
    """实例凭证 CRUD + 手动轮换：/api/credentials/"""

    queryset = OpsInstanceCredentialModel.objects.all().select_related("instance")
    serializer_class = OpsInstanceCredentialModelSerializer
    search_fields = ["db_username", "instance__host", "description"]

    @action(detail=True, methods=["post"], permission_classes=[IsAdminUser])
    def rotate(self, request, pk=None):
        """手动触发一次轮换；操作人强制取登录账号，不接受客户端伪造。"""
        credential = self.get_object()
        force = str(request.data.get("force", "")).lower() in ("1", "true", "yes")
        client_ip = request.META.get("REMOTE_ADDR") or None
        ok, log, message = rotate_one(
            credential,
            trigger_type=TriggerType.FORCE if force else TriggerType.MANUAL,
            operator=getattr(request.user, "username", "")[:32],
            force=force,
            client_ip=client_ip,
        )
        if not ok:
            return Response({"detail": message}, status=status.HTTP_400_BAD_REQUEST)
        return Response(
            OpsPasswordRotateLogModelSerializer(log).data,
            status=status.HTTP_201_CREATED,
        )
