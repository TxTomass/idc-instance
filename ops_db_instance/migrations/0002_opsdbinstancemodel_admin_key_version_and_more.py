"""P0：实例自带 db_type / 管理凭据 / 主库地址。

回填规则：有 cluster 的取 cluster.db_type；无 cluster 的按端口启发式
（5432/5433/5434/5435 -> postgresql，其余 mysql）。从库/代理自动指向同集群主库。
"""

from django.db import migrations, models


def backfill_instance_fields(apps, schema_editor):
    Instance = apps.get_model("ops_db_instance", "OpsDbInstanceModel")
    Cluster = apps.get_model("ops_cluster", "OpsClusterModel")
    for inst in Instance.objects.all().iterator():
        db_type = "mysql"
        if inst.cluster_id:
            cluster = Cluster.objects.filter(pk=inst.cluster_id).first()
            if cluster and cluster.db_type:
                db_type = cluster.db_type
        elif inst.port in (5432, 5433, 5434, 5435):
            db_type = "postgresql"

        inst.db_type = db_type
        fields = ["db_type"]

        if inst.db_role in ("slave", "proxy") and inst.cluster_id:
            master = (
                Instance.objects.filter(
                    cluster_id=inst.cluster_id, db_role="master", is_deleted=False
                )
                .exclude(pk=inst.pk)
                .order_by("id")
                .first()
            )
            if master:
                inst.master_host = master.host
                inst.master_port = master.port
                fields += ["master_host", "master_port"]
        inst.save(update_fields=fields)


def noop_reverse(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('ops_db_instance', '0001_initial'),
    ]

    operations = [
        migrations.AddField(
            model_name='opsdbinstancemodel',
            name='admin_key_version',
            field=models.PositiveSmallIntegerField(default=1, verbose_name='管理密码密钥版本'),
        ),
        migrations.AddField(
            model_name='opsdbinstancemodel',
            name='admin_password_enc',
            field=models.BinaryField(blank=True, null=True, verbose_name='管理账号密码(密文)'),
        ),
        migrations.AddField(
            model_name='opsdbinstancemodel',
            name='admin_user',
            field=models.CharField(blank=True, default='', max_length=64, verbose_name='管理账号'),
        ),
        migrations.AddField(
            model_name='opsdbinstancemodel',
            name='db_type',
            field=models.CharField(choices=[('mysql', 'MySQL'), ('postgresql', 'PostgreSQL')], default='mysql', help_text='实例自身属性；实例可以没有 cluster，不能从 cluster 推导', max_length=16, verbose_name='数据库类型'),
        ),
        migrations.AddField(
            model_name='opsdbinstancemodel',
            name='master_host',
            field=models.CharField(blank=True, default='', max_length=128, verbose_name='主库地址'),
        ),
        migrations.AddField(
            model_name='opsdbinstancemodel',
            name='master_port',
            field=models.IntegerField(default=3306, verbose_name='主库端口'),
        ),
        migrations.RunPython(backfill_instance_fields, noop_reverse),
    ]
