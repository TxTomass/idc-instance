from django.contrib import admin

from ops_secret_access_log.models import SecretAccessLogModel


@admin.register(SecretAccessLogModel)
class SecretAccessLogAdmin(admin.ModelAdmin):
    """审计日志后台只读：不提供新增/修改/删除入口。"""

    list_display = (
        "id",
        "accessor",
        "access_type",
        "result",
        "client_ip",
        "credential",
        "created_at",
    )
    list_filter = ("access_type", "result")
    search_fields = ("accessor", "client_ip", "deny_reason")
    readonly_fields = [field.name for field in SecretAccessLogModel._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
