"""探测记录：instance 收紧为非空，并清理历史脏数据。

背景：模型此前 instance=null=True，通用 CRUD 可补录无实例的探测日志，
这类记录没有业务含义（探测目标都没有）。本迁移：
1. 先删除 instance_id IS NULL 的脏记录（若当前环境有）；
2. 再把字段改为 NOT NULL。

顺序很重要：必须先清理再 AlterField，否则有脏行的环境会在改约束时报
IntegrityError。当前业务库实测 0 行，但其他环境/备份不保证，故保留清理步骤。
"""

import django.db.models.deletion
from django.db import migrations, models


def delete_orphan_probe_logs(apps, schema_editor):
    ProbeLog = apps.get_model("ops_instance_probe_log", "OpsInstanceProbeLogModel")
    orphaned = ProbeLog.objects.filter(instance_id__isnull=True)
    count = orphaned.count()
    if count:
        orphaned.delete()
    print(f"[probe-log] 清理无实例探测记录 {count} 条")


def noop_reverse(apps, schema_editor):
    # 收紧不可逆：回滚不会恢复已删除的脏行，也不会把字段改回可空。
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('ops_instance_probe_log', '0001_initial'),
    ]

    operations = [
        migrations.RunPython(delete_orphan_probe_logs, noop_reverse),
        migrations.AlterField(
            model_name='opsinstanceprobelogmodel',
            name='instance',
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name='probe_logs',
                to='ops_db_instance.opsdbinstancemodel',
                verbose_name='实例',
            ),
        ),
    ]
