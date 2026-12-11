from django.db import models

from common.models.base_models import BaseModel
from ops_department.models import OpsDepartmentModel


class OpsClusterModel(BaseModel):
    """集群表：一个部门可有多个集群。"""

    name = models.CharField('集群名称', max_length=64, unique=True)
    # MySQL , PostgreSQL
    db_type = models.CharField("数据库类型", max_length=16, default='mysql')
    db_version = models.CharField("数据库版本", max_length=16, blank=True, default='')

    department = models.ForeignKey(
        OpsDepartmentModel,
        on_delete=models.RESTRICT,
        related_name="clusters",
        null=True,
        blank=True,
        verbose_name="归属部门",
    )

    description = models.CharField('描述', max_length=255, blank=True, default='')


    class Meta:
        db_table = "ops_cluster"
        verbose_name = "集群表"

    def __str__(self):
        return self.name