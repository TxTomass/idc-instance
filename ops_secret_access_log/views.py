from rest_framework import mixins, viewsets
from rest_framework.filters import SearchFilter

from common.filters import NameFilterBackend
from ops_secret_access_log.models import SecretAccessLogModel
from ops_secret_access_log.serializer import SecretAccessLogModelSerializer


class SecretAccessLogViewSet(
    mixins.CreateModelMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    """
        凭证访问审计：/api/secret-access-logs/
        审计表只允许追加，故仅开放 list / retrieve / create；
        PUT / PATCH / DELETE 未绑定，访问会返回 405。
    """

    queryset = SecretAccessLogModel.objects.all().select_related(
        "credential", "credential__instance"
    )
    serializer_class = SecretAccessLogModelSerializer
    filter_backends = [NameFilterBackend, SearchFilter]
    search_fields = ["accessor", "client_ip", "deny_reason", "credential__db_username"]
