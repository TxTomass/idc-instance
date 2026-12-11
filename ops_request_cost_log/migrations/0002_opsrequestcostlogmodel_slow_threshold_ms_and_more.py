# 把 is_slow 从「存阈值 500 的 SMALLINT」改成「存判断结果的 BOOLEAN」，
# 并把阈值挪到 slow_threshold_ms 做行内快照。
#
# 关键顺序：MySQL 的 BOOLEAN 实际是 TINYINT(1)（有符号范围 -128~127），
# 直接 ALTER 会把存量 500 变成 "Out of range value" 报错（STRICT_TRANS_TABLES 下），
# 所以必须先回填成 0/1，再改列类型。

from django.db import migrations, models


def backfill_is_slow(apps, schema_editor):
    """存量行按 duration_ms >= 500 回填真实判断结果（阈值取历史常量 500）。"""
    OpsRequestCostLogModel = apps.get_model('ops_request_cost_log', 'OpsRequestCostLogModel')
    OpsRequestCostLogModel.objects.filter(duration_ms__gte=500).update(is_slow=True)
    OpsRequestCostLogModel.objects.filter(duration_ms__lt=500).update(is_slow=False)


def reverse_backfill(apps, schema_editor):
    """回滚时把 true/false 还原成旧的「阈值 500」语义，保证可逆。"""
    OpsRequestCostLogModel = apps.get_model('ops_request_cost_log', 'OpsRequestCostLogModel')
    OpsRequestCostLogModel.objects.update(is_slow=500)


class Migration(migrations.Migration):

    dependencies = [
        ('ops_request_cost_log', '0001_initial'),
    ]

    operations = [
        migrations.AddField(
            model_name='opsrequestcostlogmodel',
            name='slow_threshold_ms',
            field=models.PositiveSmallIntegerField(default=500, verbose_name='慢请求阈值(ms)'),
        ),
        migrations.RunPython(backfill_is_slow, reverse_backfill),
        migrations.AlterField(
            model_name='opsrequestcostlogmodel',
            name='is_slow',
            field=models.BooleanField(default=False, verbose_name='是否慢请求'),
        ),
    ]
