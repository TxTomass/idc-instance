from django.db.models import ProtectedError
from django.db.models.deletion import RestrictedError
from rest_framework import status, viewsets
from rest_framework.filters import SearchFilter
from rest_framework.response import Response

from common.filters import NameFilterBackend


class SoftDeleteModelViewSet(viewsets.ModelViewSet):
    """
        统一 CRUD 基类：软删过滤 + 外键受限保护。
    """

    filter_backends = [NameFilterBackend, SearchFilter]

    def get_queryset(self):
        queryset = super().get_queryset()
        if self._supports_soft_delete():
            queryset = queryset.filter(is_deleted=False)
        if not queryset.model._meta.ordering:
            queryset = queryset.order_by("-id")
        return queryset

    def _supports_soft_delete(self):
        model = self.queryset.model
        return any(field.name == "is_deleted" for field in model._meta.get_fields())

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        try:
            if self._supports_soft_delete():
                # 软删要把操作人写进 deleted_by，审计才知道是谁删的
                instance.delete(operator=getattr(request.user, "username", "") or "")
            else:
                instance.delete()
        except (ProtectedError, RestrictedError):
            return Response(
                {"detail": "存在关联记录（on_delete=PROTECT/RESTRICT），请先处理关联数据再删除"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(status=status.HTTP_204_NO_CONTENT)
