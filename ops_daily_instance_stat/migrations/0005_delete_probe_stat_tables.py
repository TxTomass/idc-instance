# 下线探活指标汇总：ops_daily_instances_probe_stat 与
# ops_daily_instances_probe_stat_log 两张表整体删除。
#
# 原因：需求 4 只要求「按部门、集群两个维度统计实例数量」，探活 / 轮换指标
# 属于另一层口径，原始明细已经落在 ops_instance_probe_log、
# ops_password_rotate_log 里，需要时按天聚合即可，再单独存一份汇总表是冗余，
# 还多一份需要维护的「一天一条」幂等逻辑。
#
# 删除顺序不能颠倒：log 表有指向主表的外键，先删主表的 M2M 字段声明，
# 再删关联表，最后删主表。MySQL 的 DDL 不在事务里，中途失败会留下半张表，
# 回滚时按相反顺序手工 DROP 即可。

from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('ops_daily_instance_stat', '0004_split_department_and_cluster_dimension'),
    ]

    operations = [
        migrations.RemoveField(
            model_name='opsdailyinstancesprobestatmodel',
            name='probe_logs',
        ),
        migrations.DeleteModel(
            name='OpsDailyInstancesProbeStatLogModel',
        ),
        migrations.DeleteModel(
            name='OpsDailyInstancesProbeStatModel',
        ),
    ]
