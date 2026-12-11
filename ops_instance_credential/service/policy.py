"""轮换策略：周期、退避、超时、错峰、并发与健康阈值。

所有阈值只在 get_policy() 一处读取 settings，
旧实现里 _setting() 散落在六个函数中，改一个口径要全文件找。
"""

from dataclasses import dataclass
from datetime import timedelta

from django.conf import settings
from django.db.models import Q
from django.utils import timezone

from common.models.bussiness_models import RotateLogStatus, RotateStatus
from ops_instance_credential.models import OpsInstanceCredentialModel
from ops_instance_credential.service.jitter import bucket_of, current_slot

# 等待外部确认的状态：这些日志若超时由 expire 收尾
PENDING_CONFIRM_STATUSES = (
    RotateLogStatus.SHADOW_ACCOUNT_CREATED,
    RotateLogStatus.DUAL_PASSWORD_SET,
)


@dataclass(frozen=True)
class RotationPolicy:
    """一次轮换用到的全部可调参数，测试里可直接替换。"""

    default_cycle_hours: int = 12
    new_password_length: int = 24
    wait_dual_confirm: bool = False
    switch_timeout_minutes: int = 30
    scan_limit: int = 100
    # 错峰：0 表示关闭
    jitter_window_minutes: int = 120
    hash_scan_cap: int = 5000
    # 并发闸门
    max_concurrent: int = 10
    semaphore_ttl: int = 300
    semaphore_wait: int = 0
    # 健康度：0 表示对应项不检查
    health_max_conn_pct: int = 80
    health_max_running: int = 0
    # 双密码旧口令保留时长
    dual_retain_hours: int = 12


def get_policy():
    """每次现读 settings，兼容运行期改配置与测试 monkeypatch。"""
    return RotationPolicy(
        default_cycle_hours=int(getattr(settings, "ROTATE_DEFAULT_CYCLE_HOURS", 12)),
        new_password_length=int(getattr(settings, "ROTATE_PASSWORD_LENGTH", 24)),
        wait_dual_confirm=bool(getattr(settings, "ROTATE_WAIT_DUAL_CONFIRM", False)),
        switch_timeout_minutes=int(
            getattr(settings, "ROTATE_SWITCH_TIMEOUT_MINUTES", 30)
        ),
        scan_limit=int(getattr(settings, "ROTATION_SCAN_LIMIT", 100)),
        jitter_window_minutes=int(
            getattr(settings, "ROTATE_JITTER_WINDOW_MINUTES", 120)
        ),
        hash_scan_cap=int(getattr(settings, "ROTATE_HASH_SCAN_CAP", 5000)),
        max_concurrent=int(getattr(settings, "ROTATE_MAX_CONCURRENT", 10)),
        semaphore_ttl=int(getattr(settings, "ROTATE_SEMAPHORE_TTL", 300)),
        semaphore_wait=int(getattr(settings, "ROTATE_SEMAPHORE_WAIT", 0)),
        health_max_conn_pct=int(getattr(settings, "ROTATE_HEALTH_MAX_CONN_PCT", 80)),
        health_max_running=int(getattr(settings, "ROTATE_HEALTH_MAX_RUNNING", 0)),
        dual_retain_hours=int(getattr(settings, "ROTATE_DUAL_RETAIN_HOURS", 12)),
    )


def cycle_hours(credential, policy=None):
    """凭证自身配置优先，未填时用全局默认周期。"""
    policy = policy or get_policy()
    return credential.rotate_cycle_hours or policy.default_cycle_hours


def next_slot(credential, now, cycle=None):
    """按 last_rotate_at 锚点推进，避免 now+cycle 造成的周期漂移。"""
    anchor = credential.last_rotate_at or credential.next_rotate_at or now
    step = timedelta(hours=cycle or cycle_hours(credential))
    next_at = anchor + step
    while next_at <= now:
        next_at += step
    return next_at


def retry_delay(retry_count):
    """失败后指数退避：1h / 2h / 4h ... 上限 24h。"""
    return timedelta(hours=min(24, 2 ** max(0, int(retry_count or 0))))


def _due_base(now):
    """到期条件：自动轮换开启、非 ROTATING、next_rotate_at 到点或为空。"""
    return (
        OpsInstanceCredentialModel.objects.filter(auto_rotate=True)
        .exclude(rotate_status=RotateStatus.ROTATING)
        .filter(Q(next_rotate_at__isnull=True) | Q(next_rotate_at__lte=now))
    )


def due_queryset(now=None, only_slot=None, policy=None):
    """本次该轮换的凭证。

    only_slot 非 None 时启用错峰：只返回「凭证哈希槽位 == 当前槽位」的记录，
    于是同一时刻到期的 N 个凭证被摊到 jitter_window_minutes 内，每分钟只跑一小批。

    取 id 的顺序仍是 next_rotate_at 升序，最老的先处理；
    候选集用 hash_scan_cap 而不是 scan_limit——只取 scan_limit 条会让窄槽位几乎命中不到。
    """
    policy = policy or get_policy()
    now = now or timezone.now()
    qs = _due_base(now).order_by("next_rotate_at")

    if only_slot is None:
        return qs.select_related("instance")[: policy.scan_limit]

    slots = max(1, policy.jitter_window_minutes)
    cap = max(policy.scan_limit, policy.hash_scan_cap)
    candidates = list(qs.values_list("pk", flat=True)[:cap])
    picked = [pk for pk in candidates if bucket_of(pk, slots) == only_slot][
        : policy.scan_limit
    ]
    if not picked:
        return OpsInstanceCredentialModel.objects.none()
    return (
        OpsInstanceCredentialModel.objects.filter(pk__in=picked)
        .select_related("instance")
        .order_by("next_rotate_at")
    )


def slot_now(now=None, policy=None):
    """当前分钟对应的槽位号；关闭错峰时返回 None。"""
    policy = policy or get_policy()
    window = policy.jitter_window_minutes
    if window <= 0:
        return None
    return current_slot(now or timezone.now(), window)


def defer_until(now=None, policy=None):
    """被跳过的凭证下次可执行的时间：下一个窗口起点。"""
    policy = policy or get_policy()
    now = now or timezone.now()
    window = policy.jitter_window_minutes
    if window <= 0:
        return now + timedelta(minutes=10)
    return now + timedelta(minutes=window)
