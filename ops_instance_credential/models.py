from django.db import models

from common.models.base_models import BaseModel

from common.models.bussiness_models import AccountType, RotateMode, RotateStatus
from ops_db_instance.models import OpsDbInstanceModel


class OpsInstanceCredentialModel(BaseModel):
    """实例凭证表：一个实例有多个账号，实例清理时凭证随之清理。"""

    # id = models.BigAutoField("实例凭证主键")
    instance = models.ForeignKey(
        OpsDbInstanceModel,
        on_delete=models.CASCADE,
        related_name="credentials",
        null=True,
        blank=True,
        verbose_name="实例",
    )

    db_username = models.CharField("数据库账号", max_length=64)
    password_enc = models.BinaryField('数据库密码', max_length=512)
    key_version = models.PositiveSmallIntegerField('加密密钥版本',default=1)

    # 账号类型
    account_type = models.CharField('账号类型', max_length=16, choices=AccountType.choices, default=AccountType.OPS)
    auto_rotate = models.BooleanField('是否自动轮换',default=True)

    # 轮换策略
    rotate_mode = models.CharField('轮换模式', max_length=16, choices=RotateMode.choices, default=RotateMode.DUAL_PASSWORD)
    rotate_cycle_hours = models.PositiveIntegerField('轮换周期', default=12)


    # 轮换调度状态
    last_rotate_at = models.DateTimeField('上次成功轮换时间', null=True, blank=True)
    next_rotate_at = models.DateTimeField('下次计划轮换时间', null=True, blank=True, db_index=True)
    rotate_count = models.PositiveIntegerField('累计轮换次数', default=0)
    rotate_status = models.CharField('当前轮换状态', max_length=16, choices=RotateStatus.choices,
                                     default=RotateStatus.IDLE)

    description = models.CharField('备注说明', max_length=255, blank=True, default='')

    class Meta:
        db_table = "ops_instance_credential"
        verbose_name = "实例凭证表"
        unique_together = [('instance', 'db_username')]

        indexes = [
            models.Index(fields=['auto_rotate', 'next_rotate_at'], name='idx_rotate_schedule'),
        ]

    def __str__(self):
        return f'{self.instance.host}:{self.instance.port}/{self.db_username}'