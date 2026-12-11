"""收紧实例归属部门为非空。

当前业务库 0 行空值；迁移内先删除历史脏行（无部门的实例无法进入按部门统计），
再 AlterField，保证任意环境都能安全应用。
"""

from django.db import migrations, models
import django.db.models.deletion


def clean_null_department(apps, schema_editor):
    Model = apps.get_model('ops_db_instance', 'OpsDbInstanceModel')
    Model.objects.filter(department__isnull=True).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('ops_db_instance', '0002_opsdbinstancemodel_admin_key_version_and_more'),
    ]

    operations = [
        migrations.RunPython(clean_null_department, migrations.RunPython.noop),
        migrations.AlterField(
            model_name='opsdbinstancemodel',
            name='department',
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.RESTRICT,
                related_name='instances',
                to='ops_department.opsdepartmentmodel',
                verbose_name='部门',
            ),
        ),
    ]
