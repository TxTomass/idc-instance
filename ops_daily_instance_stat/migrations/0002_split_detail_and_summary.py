"""每日统计拆表：明细表 + 三粒度汇总表。

数据迁移策略：
  - 旧表中 instance 非空的「单实例明细行」→ 搬到新明细表；
  - 旧表中 instance 为空的「汇总行」→ 映射到新汇总表的三种 scope，
    并用 dept_key / cluster_key（0 = 不限）填唯一约束字段，避免 NULL 失效。
"""

from django.db import migrations, models
import django.db.models.deletion


METRIC_FIELDS = [
    'stat_date',
    'probe_total', 'probe_success', 'probe_fail', 'avg_probe_rate', 'avg_latency_ms',
    'rotate_total', 'rotate_success', 'rotate_fail', 'avg_rotate_rate',
    'api_call_total', 'api_call_avg_ms',
    'created_by', 'updated_by',
]


def split_rows(apps, schema_editor):
    OldStat = apps.get_model('ops_daily_instance_stat', 'OpsDailyInstanceStatModel')
    Detail = apps.get_model('ops_daily_instance_stat', 'OpsDailyInstanceStatDetailModel')
    Instance = apps.get_model('ops_db_instance', 'OpsDbInstanceModel')

    for row in OldStat.objects.all().iterator():
        metrics = {f: getattr(row, f) for f in METRIC_FIELDS}

        if row.instance_id is not None:
            # 明细行：部门取行内值，缺失时回退到实例的当前部门
            dept_id = row.department_id
            if dept_id is None:
                dept_id = (
                    Instance.objects.filter(pk=row.instance_id)
                    .values_list('department_id', flat=True).first()
                )
            if dept_id is None:
                continue  # 极端脏数据：无实例部门，丢弃
            Detail.objects.create(
                instance_id=row.instance_id,
                department_id=dept_id,
                cluster_id=row.cluster_id,
                **metrics,
            )
            row.delete()
        else:
            # 汇总行：按 dept/cluster 组合映射 scope；全空行（全局汇总）新模型不支持，丢弃
            dept, cluster = row.department_id, row.cluster_id
            if dept and cluster:
                row.scope, row.dept_key, row.cluster_key = 'dept_cluster', dept, cluster
            elif dept:
                row.scope, row.dept_key, row.cluster_key = 'dept', dept, 0
            elif cluster:
                row.scope, row.dept_key, row.cluster_key = 'cluster', 0, cluster
            else:
                row.delete()
                continue
            row.save(update_fields=['scope', 'dept_key', 'cluster_key'])


class Migration(migrations.Migration):

    dependencies = [
        ('ops_db_instance', '0003_force_department_not_null'),
        ('ops_daily_instance_stat', '0001_initial'),
    ]

    operations = [
        migrations.CreateModel(
            name='OpsDailyInstanceStatDetailModel',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('created_at', models.DateTimeField(auto_now_add=True, verbose_name='创建时间')),
                ('created_by', models.CharField(blank=True, default='', max_length=100, verbose_name='创建人名称')),
                ('updated_at', models.DateTimeField(auto_now=True, verbose_name='修改时间')),
                ('updated_by', models.CharField(blank=True, default='', max_length=100, verbose_name='修改人名称')),
                ('stat_date', models.DateField(db_index=True, verbose_name='统计时间')),
                ('probe_total', models.PositiveIntegerField(default=0, verbose_name='探活总次数')),
                ('probe_success', models.PositiveIntegerField(default=0, verbose_name='探活成功次数')),
                ('probe_fail', models.PositiveIntegerField(default=0, verbose_name='探活失败次数')),
                ('avg_probe_rate', models.PositiveIntegerField(default=0, verbose_name='探活成功率')),
                ('avg_latency_ms', models.PositiveIntegerField(default=0, verbose_name='平均延迟(毫秒)')),
                ('rotate_total', models.PositiveIntegerField(default=0, verbose_name='轮换次数')),
                ('rotate_success', models.PositiveIntegerField(default=0, verbose_name='轮换成功次数')),
                ('rotate_fail', models.PositiveIntegerField(default=0, verbose_name='轮换失败次数')),
                ('avg_rotate_rate', models.PositiveIntegerField(default=0, verbose_name='轮换成功率')),
                ('api_call_total', models.PositiveIntegerField(default=0, verbose_name='API调用总次数')),
                ('api_call_avg_ms', models.PositiveIntegerField(default=0, verbose_name='API平均耗时(毫秒)')),
                ('cluster', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.RESTRICT, related_name='daily_stat_details', to='ops_cluster.opsclustermodel', verbose_name='集群')),
                ('department', models.ForeignKey(on_delete=django.db.models.deletion.RESTRICT, related_name='daily_stat_details', to='ops_department.opsdepartmentmodel', verbose_name='部门')),
                ('instance', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='daily_stat_details', to='ops_db_instance.opsdbinstancemodel', verbose_name='数据库实例')),
            ],
            options={
                'verbose_name': '每日实例统计明细表',
                'db_table': 'ops_daily_instance_stat_detail',
                'unique_together': {('stat_date', 'instance')},
                'indexes': [models.Index(fields=['stat_date'], name='idx_stat_detail_date')],
            },
        ),
        migrations.AddField(
            model_name='opsdailyinstancestatmodel',
            name='scope',
            field=models.CharField(choices=[('dept_cluster', '部门×集群'), ('dept', '部门'), ('cluster', '集群')], default='dept_cluster', max_length=16, verbose_name='统计粒度'),
        ),
        migrations.AddField(
            model_name='opsdailyinstancestatmodel',
            name='dept_key',
            field=models.PositiveIntegerField(default=0, verbose_name='部门键(0=不限)'),
        ),
        migrations.AddField(
            model_name='opsdailyinstancestatmodel',
            name='cluster_key',
            field=models.PositiveIntegerField(default=0, verbose_name='集群键(0=不限)'),
        ),
        migrations.RunPython(split_rows, migrations.RunPython.noop),
        # 必须先换唯一约束（此时 state 里仍有 instance 字段可定位旧索引），
        # 再删 instance 列；否则 Django 删旧索引时按 state 找不到该字段而报错。
        migrations.AlterUniqueTogether(
            name='opsdailyinstancestatmodel',
            unique_together={('stat_date', 'scope', 'dept_key', 'cluster_key')},
        ),
        migrations.RemoveField(
            model_name='opsdailyinstancestatmodel',
            name='instance',
        ),
        migrations.AlterModelOptions(
            name='opsdailyinstancestatmodel',
            options={'verbose_name': '每日实例统计汇总表'},
        ),
    ]
