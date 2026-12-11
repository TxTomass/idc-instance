from django.db import models

from common.models.base_models import ProBaseModel
from common.models.bussiness_models import DbRole, DbType, InstanceStatus
from ops_cluster.models import OpsClusterModel
from ops_department.models import OpsDepartmentModel


class OpsDbInstanceModel(ProBaseModel):
    """数据库实例表：归属集群与部门（department 为冗余字段，便于按部门统计）。"""

    cluster = models.ForeignKey(
        OpsClusterModel,
        on_delete=models.RESTRICT,
        related_name="instances",
        null=True,
        blank=True,
        verbose_name="集群",
    )
    department = models.ForeignKey(
        OpsDepartmentModel,
        on_delete=models.RESTRICT,
        related_name="instances",
        verbose_name="部门",
    )

    host = models.CharField('主机地址', max_length=128)
    port = models.IntegerField('端口', default=3306)
    db_type = models.CharField(
        '数据库类型', max_length=16, choices=DbType.choices, default=DbType.MYSQL,
        help_text='实例自身属性；实例可以没有 cluster，不能从 cluster 推导',
    )
    db_role = models.CharField('实例角色', max_length=16, choices=DbRole.choices, default=DbRole.MASTER)
    status = models.CharField('运行状态', max_length=16, choices=InstanceStatus.choices, default=InstanceStatus.UNKNOWN)

    # --- 真改密所需的连接信息 -------------------------------------------------
    admin_user = models.CharField('管理账号', max_length=64, blank=True, default='')
    admin_password_enc = models.BinaryField('管理账号密码(密文)', null=True, blank=True)
    admin_key_version = models.PositiveSmallIntegerField('管理密码密钥版本', default=1)
    # 从库/代理的写操作（改密）必须打到主库，否则在只读库上会失败。
    master_host = models.CharField('主库地址', max_length=128, blank=True, default='')
    master_port = models.IntegerField('主库端口', default=3306)

    last_probe_at = models.DateTimeField('最后探测时间', null=True, blank=True)
    last_probe_result = models.BooleanField('最后探测结果', null=True, blank=True)

    description = models.CharField('描述', max_length=255, blank=True, default='')

    class Meta:
        db_table = "ops_db_instance"
        verbose_name = "数据库实例表"
        unique_together = [
            ('host', 'port')
        ]

        indexes = [
            models.Index(fields=['cluster', 'db_role'], name='idx_cluster_role'),
            models.Index(fields=['status', 'is_deleted'], name='idx_status_deleted'),
        ]

    def __str__(self):
        return f'{self.host}:{self.port}'
