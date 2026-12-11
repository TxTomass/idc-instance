
from django.db import models

from common.models.base_models import BaseModel
from ops_cluster.models import OpsClusterModel
from ops_db_instance.models import OpsDbInstanceModel
from ops_department.models import OpsDepartmentModel


class OpsDailyInstancesStatModel(BaseModel):
    """每日实例数量统计（部门维度）：每天每部门一行。"""

    stat_date = models.DateField('统计时间')
    department = models.ForeignKey(
        OpsDepartmentModel,
        on_delete=models.CASCADE,
        related_name='daily_instance_stats',
        verbose_name='部门',
    )
    instance_total = models.PositiveIntegerField('实例数量', default=0)

    instances = models.ManyToManyField(
        OpsDbInstanceModel,
        through='OpsDailyInstancesStatInstanceModel',
        related_name='daily_instance_stats',
        verbose_name='本次统计的实例',
    )

    class Meta:
        db_table = 'ops_daily_instances_stat'
        verbose_name = '每日实例数量统计表（部门维度）'
        ordering = ['-stat_date', 'department_id']
        unique_together = [('stat_date', 'department')]

    def __str__(self):
        return f'{self.stat_date} 部门{self.department_id} 实例 {self.instance_total}'


class OpsDailyInstancesStatInstanceModel(BaseModel):
    """部门维度统计 ↔ 实例 的 M2M 关联表。"""

    stat = models.ForeignKey(
        OpsDailyInstancesStatModel,
        on_delete=models.CASCADE,
        related_name='instance_links',
        verbose_name='统计记录',
    )
    instance = models.ForeignKey(
        OpsDbInstanceModel,
        on_delete=models.CASCADE,
        related_name='daily_instance_stat_links',
        verbose_name='实例',
    )

    class Meta:
        db_table = 'ops_daily_instances_stat_instance'
        verbose_name = '每日实例统计-实例关联表'
        unique_together = [('stat', 'instance')]
        indexes = [
            models.Index(fields=['instance'], name='idx_daily_inst_stat_inst'),
        ]


class OpsDailyClusterInstancesStatModel(BaseModel):
    """每日实例数量统计（集群维度）：每天每集群一行，cluster_key=0 表示未归类。"""

    stat_date = models.DateField('统计时间')
    cluster = models.ForeignKey(
        OpsClusterModel,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='daily_instance_stats',
        verbose_name='集群',
    )
    # 唯一约束用的显式键：集群 id，0 表示「未归类」；不能用 NULL 参与唯一约束
    cluster_key = models.PositiveIntegerField('集群键(0=未归类)', default=0)
    instance_total = models.PositiveIntegerField('实例数量', default=0)

    instances = models.ManyToManyField(
        OpsDbInstanceModel,
        through='OpsDailyClusterInstancesStatInstanceModel',
        related_name='daily_cluster_instance_stats',
        verbose_name='本次统计的实例',
    )

    class Meta:
        db_table = 'ops_daily_cluster_instances_stat'
        verbose_name = '每日实例数量统计表（集群维度）'
        ordering = ['-stat_date', 'cluster_key']
        unique_together = [('stat_date', 'cluster_key')]

    def __str__(self):
        label = self.cluster.name if self.cluster_id else '未归类'
        return f'{self.stat_date} 集群{label} 实例 {self.instance_total}'


class OpsDailyClusterInstancesStatInstanceModel(BaseModel):
    """集群维度统计 ↔ 实例 的 M2M 关联表。"""

    stat = models.ForeignKey(
        OpsDailyClusterInstancesStatModel,
        on_delete=models.CASCADE,
        related_name='instance_links',
        verbose_name='统计记录',
    )
    instance = models.ForeignKey(
        OpsDbInstanceModel,
        on_delete=models.CASCADE,
        related_name='daily_cluster_instance_stat_links',
        verbose_name='实例',
    )

    class Meta:
        db_table = 'ops_daily_cluster_instances_stat_instance'
        verbose_name = '每日集群实例统计-实例关联表'
        unique_together = [('stat', 'instance')]
        indexes = [
            models.Index(fields=['instance'], name='idx_daily_clu_stat_inst'),
        ]
