"""账号体系统一为运维管理员：物理改写存量 app/monitor/backup/repl -> ops。"""

from django.db import migrations, models


def unify_account_type(apps, schema_editor):
    Credential = apps.get_model("ops_instance_credential", "OpsInstanceCredentialModel")
    Credential.objects.exclude(account_type="ops").update(account_type="ops")


def noop_reverse(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('ops_instance_credential', '0002_alter_opsinstancecredentialmodel_account_type'),
    ]

    operations = [
        migrations.AlterField(
            model_name='opsinstancecredentialmodel',
            name='account_type',
            field=models.CharField(choices=[('ops', '运维管理员')], default='ops', max_length=16, verbose_name='账号类型'),
        ),
        migrations.RunPython(unify_account_type, noop_reverse),
    ]
