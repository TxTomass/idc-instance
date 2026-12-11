# 需求 4 是「按部门和集群维度统计实例数量」，原来的 ops_daily_instances_stat 是
# 「一天一条全局记录」，结构上表达不了两个维度，这里改成两张维度表：
#
#   ops_daily_instances_stat            部门维度：每天每部门一行，(stat_date, department) 唯一
#   ops_daily_cluster_instances_stat    集群维度：每天每集群一行，(stat_date, cluster_key) 唯一
#                                        cluster_key=0 表示「未归类」，避免 NULL 让唯一约束失效
#
# 旧表里只有一条全局记录（演示数据），无法映射到任一维度，直接清空；迁移后重跑一次
# 统计任务（或调 POST /api/daily-stats/trigger/）即可按部门、集群重建。

import django.db.models.deletion
from django.db import migrations, models


def clear_legacy_rows(apps, schema_editor):
    """清空旧的「全局一天一条」统计行及其 M2M 关联。"""
    Stat = apps.get_model('ops_daily_instance_stat', 'OpsDailyInstancesStatModel')
    Stat.objects.all().delete()


class Migration(migrations.Migration):

    dependencies = [
        ('ops_daily_instance_stat', '0003_alter_opsdailyinstancestatmodel_unique_together_and_more'),
        ('ops_cluster', '0001_initial'),
        ('ops_department', '0001_initial'),
        ('ops_db_instance', '0003_force_department_not_null'),
    ]

    operations = [
        migrations.RunPython(clear_legacy_rows, migrations.RunPython.noop),
        # stat_date 不再是全局唯一，唯一性改为 (stat_date, department)
        migrations.AlterField(
            model_name='opsdailyinstancesstatmodel',
            name='stat_date',
            field=models.DateField(verbose_name='统计时间'),
        ),
        migrations.AddField(
            model_name='opsdailyinstancesstatmodel',
            name='department',
            field=models.ForeignKey(
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name='daily_instance_stats',
                to='ops_department.opsdepartmentmodel',
                verbose_name='部门',
            ),
        ),
        # 旧行已清空，可以立即收紧非空
        migrations.AlterField(
            model_name='opsdailyinstancesstatmodel',
            name='department',
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name='daily_instance_stats',
                to='ops_department.opsdepartmentmodel',
                verbose_name='部门',
            ),
        ),
        migrations.AlterUniqueTogether(
            name='opsdailyinstancesstatmodel',
            unique_together={('stat_date', 'department')},
        ),
        migrations.AlterModelOptions(
            name='opsdailyinstancesstatmodel',
            options={
                'verbose_name': '每日实例数量统计表（部门维度）',
                'ordering': ['-stat_date', 'department_id'],
            },
        ),
        migrations.CreateModel(
            name='OpsDailyClusterInstancesStatInstanceModel',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('created_at', models.DateTimeField(auto_now_add=True, verbose_name='创建时间')),
                ('created_by', models.CharField(blank=True, default='', max_length=100, verbose_name='创建人名称')),
                ('updated_at', models.DateTimeField(auto_now=True, verbose_name='修改时间')),
                ('updated_by', models.CharField(blank=True, default='', max_length=100, verbose_name='修改人名称')),
                ('instance', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='daily_cluster_instance_stat_links', to='ops_db_instance.opsdbinstancemodel', verbose_name='实例')),
            ],
            options={
                'verbose_name': '每日集群实例统计-实例关联表',
                'db_table': 'ops_daily_cluster_instances_stat_instance',
            },
        ),
        migrations.CreateModel(
            name='OpsDailyClusterInstancesStatModel',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('created_at', models.DateTimeField(auto_now_add=True, verbose_name='创建时间')),
                ('created_by', models.CharField(blank=True, default='', max_length=100, verbose_name='创建人名称')),
                ('updated_at', models.DateTimeField(auto_now=True, verbose_name='修改时间')),
                ('updated_by', models.CharField(blank=True, default='', max_length=100, verbose_name='修改人名称')),
                ('stat_date', models.DateField(verbose_name='统计时间')),
                ('cluster_key', models.PositiveIntegerField(default=0, verbose_name='集群键(0=未归类)')),
                ('instance_total', models.PositiveIntegerField(default=0, verbose_name='实例数量')),
                ('cluster', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name='daily_instance_stats', to='ops_cluster.opsclustermodel', verbose_name='集群')),
                ('instances', models.ManyToManyField(related_name='daily_cluster_instance_stats', through='ops_daily_instance_stat.OpsDailyClusterInstancesStatInstanceModel', to='ops_db_instance.opsdbinstancemodel', verbose_name='本次统计的实例')),
            ],
            options={
                'verbose_name': '每日实例数量统计表（集群维度）',
                'db_table': 'ops_daily_cluster_instances_stat',
                'ordering': ['-stat_date', 'cluster_key'],
                'unique_together': {('stat_date', 'cluster_key')},
            },
        ),
        migrations.AddField(
            model_name='opsdailyclusterinstancesstatinstancemodel',
            name='stat',
            field=models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='instance_links', to='ops_daily_instance_stat.opsdailyclusterinstancesstatmodel', verbose_name='统计记录'),
        ),
        migrations.AddIndex(
            model_name='opsdailyclusterinstancesstatinstancemodel',
            index=models.Index(fields=['instance'], name='idx_daily_clu_stat_inst'),
        ),
        migrations.AlterUniqueTogether(
            name='opsdailyclusterinstancesstatinstancemodel',
            unique_together={('stat', 'instance')},
        ),
    ]
