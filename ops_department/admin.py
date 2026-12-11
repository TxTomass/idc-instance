from django.contrib import admin

from .models import OpsDepartmentModel


@admin.register(OpsDepartmentModel)
class OpsDepartmentAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "name",
        "leader",
        "created_at",
        "created_by",
        "updated_at",
        "updated_by",
    )
    search_fields = ("name", "leader__name")
    readonly_fields = ("created_at", "updated_at")
