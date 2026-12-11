"""把存量敏感字段密文从 v1（旧 SECRET_KEY 派生）升级到 v2（独立 FIELD_ENCRYPTION_KEY）。

用法：

    python manage.py reencrypt_secrets --dry-run   # 先看有多少要迁
    python manage.py reencrypt_secrets             # 正式重加密

涉及字段：

- ops_instance_credential.password_enc / key_version
- ops_db_instance.admin_password_enc / admin_key_version
- ops_password_rotate_log.old_password_enc / new_password_enc（该表没有版本列，
  按「先试 v2、再试 v1」判断当前版本）

注意：v1 解密依赖 LEGACY_SECRET_KEY 环境变量；全部迁完后即可移除该变量。
"""

from django.core.management.base import BaseCommand

from common.security.crypto import (
    CURRENT_KEY_VERSION,
    LEGACY_KEY_VERSION,
    DecryptError,
    decrypt_bytes,
    encrypt_bytes,
    looks_encrypted,
)
from ops_db_instance.models import OpsDbInstanceModel
from ops_instance_credential.models import OpsInstanceCredentialModel
from ops_password_rotate_log.models import OpsPasswordRotateLogModel


class Command(BaseCommand):
    help = "把 v1 历史密文重加密为 v2（独立主密钥），支持 --dry-run"

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run", action="store_true", help="只统计，不写库"
        )
        parser.add_argument(
            "--batch-size", type=int, default=500, help="每次迭代读取的行数"
        )

    def handle(self, *args, **options):
        self.dry_run = options["dry_run"]
        self.batch_size = max(1, options["batch_size"])
        self.migrated = 0
        self.skipped = 0
        self.failed = 0

        self._migrate_credentials()
        self._migrate_instances()
        self._migrate_rotate_logs()

        prefix = "[dry-run] " if self.dry_run else ""
        self.stdout.write(
            self.style.SUCCESS(
                f"{prefix}重加密完成：迁移 {self.migrated}，无需处理 {self.skipped}，"
                f"失败 {self.failed}（目标 key_version={CURRENT_KEY_VERSION}）"
            )
        )
        if self.failed:
            raise SystemExit(1)

    # --- 各表处理 ---------------------------------------------------------
    def _migrate_credentials(self):
        qs = OpsInstanceCredentialModel.objects.all().only(
            "id", "password_enc", "key_version"
        )
        for row in qs.iterator(chunk_size=self.batch_size):
            self._migrate_versioned(
                row,
                field="password_enc",
                version_field="key_version",
            )

    def _migrate_instances(self):
        qs = OpsDbInstanceModel.objects.all().only(
            "id", "admin_password_enc", "admin_key_version"
        )
        for row in qs.iterator(chunk_size=self.batch_size):
            self._migrate_versioned(
                row,
                field="admin_password_enc",
                version_field="admin_key_version",
            )

    def _migrate_rotate_logs(self):
        qs = OpsPasswordRotateLogModel.objects.all().only(
            "id", "old_password_enc", "new_password_enc"
        )
        for row in qs.iterator(chunk_size=self.batch_size):
            changed = {}
            for field in ("old_password_enc", "new_password_enc"):
                value = getattr(row, field)
                if not value or not looks_encrypted(value):
                    continue
                if self._is_current(value):
                    continue

                try:
                    plain = decrypt_bytes(value, LEGACY_KEY_VERSION)
                except DecryptError as exc:
                    self.failed += 1
                    self.stderr.write(
                        f"rotate_log {row.pk}.{field} 解密失败：{exc}"
                    )
                    continue

                changed[field] = value if self.dry_run else encrypt_bytes(plain)
                self.migrated += 1

            if changed and not self.dry_run:
                for field, value in changed.items():
                    setattr(row, field, value)
                row.save(update_fields=list(changed) + ["updated_at"])

    # --- 工具 -------------------------------------------------------------
    def _migrate_versioned(self, row, field, version_field):
        value = getattr(row, field)
        if not value or not looks_encrypted(value):
            self.skipped += 1
            return

        version = getattr(row, version_field) or LEGACY_KEY_VERSION
        if version == CURRENT_KEY_VERSION:
            self.skipped += 1
            return

        try:
            plain = decrypt_bytes(value, version)
        except DecryptError as exc:
            self.failed += 1
            self.stderr.write(f"{row.__class__.__name__} {row.pk}.{field} 解密失败：{exc}")
            return

        self.migrated += 1
        if self.dry_run:
            return

        setattr(row, field, encrypt_bytes(plain))
        setattr(row, version_field, CURRENT_KEY_VERSION)
        row.save(update_fields=[field, version_field, "updated_at"])

    @staticmethod
    def _is_current(value):
        try:
            decrypt_bytes(value, CURRENT_KEY_VERSION)
            return True
        except DecryptError:
            return False
