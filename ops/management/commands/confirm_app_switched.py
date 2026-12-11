"""管理端确认应用已切换：python manage.py confirm_app_switched <log_id>

与 HTTP 管理端点 POST /api/password-rotate-logs/{id}/confirm_app_switched/ 等价，
供 CI / 运维脚本在无 HTTP 环境下确认影子账号或双密码轮换。
"""

from django.core.management.base import BaseCommand, CommandError

from ops_instance_credential.service import confirm_app_switched, expire_pending_rotations


class Command(BaseCommand):
    help = "确认应用已切换到新口令，完成轮换提交"

    def add_arguments(self, parser):
        parser.add_argument("log_id", type=int, help="轮换日志 ID")
        parser.add_argument("--operator", default="cli", help="操作人，默认 cli")
        parser.add_argument("--timeout", action="store_true", help="仅处理已超时的待确认日志")

    def handle(self, *args, **options):
        log_id = options["log_id"]
        if options["timeout"]:
            from django.utils import timezone

            result = expire_pending_rotations(timezone.now())
            self.stdout.write(f"超时收尾：提交/跳过 {result['committed']}，回滚 {result['rolled_back']}")
            return

        ok, log, message = confirm_app_switched(
            log_id, operator=options["operator"][:32]
        )
        if not ok:
            raise CommandError(message)
        self.stdout.write(
            self.style.SUCCESS(f"日志 {log_id} 已提交：{log.status}（{message}）")
        )
