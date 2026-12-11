from django.core.management.base import BaseCommand, CommandError

from ops_instance_credential.service import audit_rotation_coverage


class Command(BaseCommand):
    help = "巡检轮换覆盖：输出没有自动轮换凭证的实例与孤立凭证"

    def add_arguments(self, parser):
        parser.add_argument(
            "--fail-on-issue",
            action="store_true",
            help="发现缺口时以非 0 退出，便于巡检脚本 / CI 判断",
        )

    def handle(self, *args, **options):
        result = audit_rotation_coverage()
        self.stdout.write(f"巡检实例数：{result['checked_instances']}")
        self.stdout.write(f"未覆盖实例：{result['uncovered_instances']}")
        self.stdout.write(f"孤立凭证：{result['orphan_credentials']}")
        if not result["healthy"]:
            self.stdout.write(self.style.WARNING("轮换覆盖存在缺口，详见 ERROR 日志"))
        else:
            self.stdout.write(self.style.SUCCESS("轮换覆盖完整"))

        if options["fail_on_issue"] and not result["healthy"]:
            raise CommandError("轮换覆盖存在缺口")
