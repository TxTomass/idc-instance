"""凭证轮换的业务能力出口。

外部（视图、管理命令、其他 app）只从这里取用例，
不要直接 import 子模块，更不要 import task。
"""

from ops_instance_credential.service.confirm import confirm_app_switched
from ops_instance_credential.service.coverage import audit_rotation_coverage
from ops_instance_credential.service.discard import discard_expired_old_passwords
from ops_instance_credential.service.expire import expire_pending_rotations
from ops_instance_credential.service.rotation import (
    apply_new_password,
    recover_stuck_rotations,
    rotate_one,
    run_due_rotation,
)

__all__ = [
    "apply_new_password",
    "audit_rotation_coverage",
    "confirm_app_switched",
    "discard_expired_old_passwords",
    "expire_pending_rotations",
    "recover_stuck_rotations",
    "rotate_one",
    "run_due_rotation",
]
