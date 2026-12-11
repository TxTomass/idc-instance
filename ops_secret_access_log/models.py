from django.db import models

from common.models.base_models import BaseModel
from common.models.bussiness_models import AccessResult, AccessType
from ops_instance_credential.models import OpsInstanceCredentialModel


class SecretAccessLogModel(BaseModel):
    """
        凭证访问审计表 ops_secret_access_log。
        只允许 INSERT：修改抛 ValueError，删除抛 ValueError（模型自身兜底；
        API 层也只开放 list / retrieve / create）。
    """

    credential = models.ForeignKey(
        OpsInstanceCredentialModel,
        verbose_name="关联凭证",
        on_delete=models.CASCADE,
        related_name="access_logs",
    )
    accessor = models.CharField('访问者', max_length=64, db_index=True)
    access_type = models.CharField('访问类型', max_length=16, choices=AccessType.choices)
    client_ip = models.GenericIPAddressField('客户端IP', null=True, blank=True)
    result = models.CharField(
        '结果', max_length=16, choices=AccessResult.choices, default=AccessResult.SUCCESS
    )
    deny_reason = models.CharField('拒绝原因', max_length=128, blank=True, default='')

    class Meta:
        db_table = 'ops_secret_access_log'
        verbose_name = '凭证访问审计'
        verbose_name_plural = '凭证访问审计'
        ordering = ['-created_at']

        indexes = [
            models.Index(fields=['credential', '-created_at'], name='idx_audit_credential_time'),
            models.Index(fields=['accessor', '-created_at'], name='idx_audit_accessor_time'),
        ]

    def __str__(self):
        return f'{self.accessor} - {self.access_type} - {self.result}'

    def save(self, *args, **kwargs):
        # 审计表只允许新增，不允许修改
        if self.pk:
            raise ValueError('审计日志不允许修改')
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError('审计日志不允许删除')
