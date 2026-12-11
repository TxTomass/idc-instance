"""旧口令保留期 + 配置中心推送字段；状态枚举新增 skipped。

背景：
- 双密码改密后旧口令不再立即丢弃，保留 ROTATE_DUAL_RETAIN_HOURS（默认 12h），
  到期由 scheduled_discard_old_passwords 回收，给应用热更新与连接池软驱逐留窗口；
- 改密成功后要把新口令推给配置中心，推送结果单独留痕，失败不影响轮换结论；
- 负载超阈值时本轮直接跳过，需要 skipped 状态与 pending 区分开（不算失败）。

四个字段都是可空或带默认值，存量行无需回填。
"""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("ops_password_rotate_log", "0002_opspasswordrotatelogmodel_shadow_username"),
    ]

    operations = [
        migrations.AddField(
            model_name="opspasswordrotatelogmodel",
            name="old_password_expires_at",
            field=models.DateTimeField(
                blank=True, db_index=True, null=True, verbose_name="旧口令过期时间"
            ),
        ),
        migrations.AddField(
            model_name="opspasswordrotatelogmodel",
            name="old_password_discarded",
            field=models.BooleanField(default=False, verbose_name="旧口令已回收"),
        ),
        migrations.AddField(
            model_name="opspasswordrotatelogmodel",
            name="discard_error",
            field=models.CharField(
                blank=True, default="", max_length=255, verbose_name="旧口令回收异常"
            ),
        ),
        migrations.AddField(
            model_name="opspasswordrotatelogmodel",
            name="webhook_notified",
            field=models.BooleanField(default=False, verbose_name="已推送配置中心"),
        ),
        migrations.AddField(
            model_name="opspasswordrotatelogmodel",
            name="webhook_error",
            field=models.CharField(
                blank=True, default="", max_length=255, verbose_name="推送异常"
            ),
        ),
        migrations.AlterField(
            model_name="opspasswordrotatelogmodel",
            name="status",
            field=models.CharField(
                choices=[
                    ("pending", "待执行"),
                    ("skipped", "本轮跳过"),
                    ("db_failed", "远端改密失败"),
                    ("dual_password_set", "已执行RETAIN"),
                    ("shadow_account_created", "影子账号已建"),
                    ("app_switched", "应用已切换"),
                    ("committed", "轮换完成"),
                    ("switch_timeout", "应用未切换"),
                    ("local_sync_failed", "本地同步失败"),
                    ("rollback", "已回滚"),
                ],
                default="pending",
                max_length=64,
                verbose_name="状态",
            ),
        ),
    ]
