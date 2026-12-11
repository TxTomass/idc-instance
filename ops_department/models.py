from django.conf import settings
from django.db import models

from common.models.base_models import ProBaseModel


class OpsDepartmentModel(ProBaseModel):
    """部门表：部门编码、名称、负责人（指向 Django 后台账号，不另建用户表）。"""

    # id = models.BigAutoField("部门主键")
    dept_code = models.CharField('部门编码', max_length=32, unique=True)
    name = models.CharField("部门名称", max_length=100)
    leader = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="departments",
        verbose_name="负责人",
    )
    sort_order = models.IntegerField('排序', default=0)
    description = models.CharField('描述', max_length=255, blank=True, default='')

    class Meta:
        db_table = "ops_department"
        verbose_name = "部门表"

        ordering = ['dept_code', 'sort_order', 'id']



    def __str__(self):
        return self.name
