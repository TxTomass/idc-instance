
from django.db import models

from common.models.base_models import BaseModel
from common.models.bussiness_models import RotateLogStatus, TriggerType
from ops_instance_credential.models import OpsInstanceCredentialModel


class OpsPasswordRotateLogModel(BaseModel):
    """密码轮换审计表：每次轮换生成一条日志，凭证删除时历史随之清理。"""

    credential = models.ForeignKey(
        OpsInstanceCredentialModel,
        on_delete=models.CASCADE,
        related_name="rotate_logs",
        null=True,
        blank=True,
        verbose_name="凭证",
    )

    # 方便查询
    instance = models.BigIntegerField("实例ID", db_index=True)
    db_username = models.CharField('数据库账号名', max_length=64)
    # 影子账号模式下实际在数据库里创建的账号名；确认/回滚都靠它定位
    shadow_username = models.CharField('影子账号名', max_length=64, blank=True, default='')

    # 密码快照
    old_password_enc = models.BinaryField('旧密码密文', max_length=512, null=True, blank=True)
    new_password_enc = models.BinaryField('新密码密文', max_length=512, null=True, blank=True)
    old_password_hash = models.CharField('旧密码SHA256', max_length=64, blank=True, default='')
    new_password_hash = models.CharField('新密码SHA256', max_length=64, blank=True, default='')

    # 轮换状态
    status = models.CharField('状态', max_length=64, choices=RotateLogStatus.choices, default=RotateLogStatus.PENDING)
    trigger_type = models.CharField('触发方式', max_length=16, choices=TriggerType.choices, default=TriggerType.CRON)
    operator = models.CharField('操作人', max_length=32, blank=True, default='')

    # 异常
    error_msg = models.CharField('异常信息', max_length=512, blank=True, default='')
    retry_count = models.PositiveSmallIntegerField('重试次数', default=0)

    # 双密码保留期：改密成功后旧口令在库端继续可用，到期才 DISCARD OLD PASSWORD。
    # 目的是给应用热更新与连接池软驱逐留窗口，避免改密瞬间业务连接全部失败。
    old_password_expires_at = models.DateTimeField('旧口令过期时间', null=True, blank=True, db_index=True)
    old_password_discarded = models.BooleanField('旧口令已回收', default=False)
    discard_error = models.CharField('旧口令回收异常', max_length=255, blank=True, default='')

    # 配置中心推送：改密成功后把新口令推给外部，失败不影响轮换结论
    webhook_notified = models.BooleanField('已推送配置中心', default=False)
    webhook_error = models.CharField('推送异常', max_length=255, blank=True, default='')

    # 时间统计
    started_at = models.DateTimeField('轮换开始时间', null=True, blank=True)
    finished_at = models.DateTimeField('轮换结束时间', null=True, blank=True)

    # 回滚统计
    rollback_at = models.DateTimeField('回滚时间', null=True, blank=True)
    rollback_by = models.CharField('回滚操作人', max_length=32, blank=True, default='')
    rollback_reason = models.CharField('回滚原因', max_length=255, blank=True, default='')

    class Meta:
        db_table = "ops_password_rotate_log"
        verbose_name = "密码轮换审计表"

        ordering = ['-created_at']

    def __str__(self):
        return f'{self.db_username} - {self.status}'

    def save(self, *args, **kwargs):
        if not self.pk and self.credential_id:
            self.instance = self.credential.instance_id
            self.db_username = self.credential.db_username
        super().save(*args, **kwargs)
