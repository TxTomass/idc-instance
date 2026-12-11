from rest_framework.filters import BaseFilterBackend


class NameFilterBackend(BaseFilterBackend):
    """
        按名称模糊过滤：query param `name=xxx` 走 `name__icontains`。
    """

    def filter_queryset(self, request, queryset, view):
        name = request.query_params.get("name")
        if not name:
            return queryset
        if not any(f.name == "name" for f in queryset.model._meta.get_fields()):
            return queryset
        return queryset.filter(name__icontains=name)
