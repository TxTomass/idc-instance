from collections import defaultdict
from datetime import datetime, time, timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from ops_cluster.models import OpsClusterModel
from ops_daily_instance_stat.models import (
    OpsDailyClusterInstancesStatInstanceModel,
    OpsDailyClusterInstancesStatModel,
    OpsDailyInstancesStatInstanceModel,
    OpsDailyInstancesStatModel,
)
from ops_db_instance.models import OpsDbInstanceModel
from ops_department.models import OpsDepartmentModel

ACTOR = 'daily-stat'
UNASSIGNED_CLUSTER_KEY = 0


def target_date(stat_date=None):
    """缺省统计“昨天”：任务在 00:00 触发，统计的是刚结束的一天。"""
    return stat_date or (timezone.localdate() - timedelta(days=1))


def snapshot_bounds(target):
    """统计口径：target 当天 24:00（次日零点）的存量快照，返回 [start, end)。"""
    tz = timezone.get_current_timezone()
    start = timezone.make_aware(datetime.combine(target, time.min), tz)
    return start, start + timedelta(days=1)


def _instance_snapshot(target):
    """统计 target 日终仍存在的实例。

    实例是软删（有 deleted_at），所以不能只看 is_deleted，要按时间回溯：

    - 快照点之后才创建的实例不计；
    - 快照点之前（含）已经软删的实例不计；
    - 已硬删（hard_delete）的实例没有 deleted_at，无法回溯，按“当日不存在”处理。

    返回 (id, department_id, cluster_id)，两张维度表共用同一份快照。
    """
    _start, end = snapshot_bounds(target)
    return list(
        OpsDbInstanceModel.objects.filter(created_at__lt=end)
        .filter(Q(deleted_at__isnull=True) | Q(deleted_at__gt=end))
        .values_list('id', 'department_id', 'cluster_id')
    )


def _department_summary(instances):
    """按部门分组：department_id -> [instance_id]。

    与集群维度口径对齐：没有实例的部门也补一个空桶，落一行 0，
    这样报表能看出「零实例部门」，而不是直接缺行。
    """
    bucket = defaultdict(list)
    for instance_id, department_id, _cluster_id in instances:
        bucket[department_id].append(instance_id)
    for department_id in OpsDepartmentModel.objects.filter(
        is_deleted=False
    ).values_list('id', flat=True):
        bucket.setdefault(department_id, [])
    return bucket


def _cluster_summary(instances):
    """按集群分组：cluster_id（0=未归类）-> [instance_id]。

    实例允许不归属集群（cluster 为空），这类实例统一落到 cluster_key=0；
    没有实例的集群也补一个空桶落 0，便于从统计表看出「空集群」。
    """
    bucket = defaultdict(list)
    for instance_id, _department_id, cluster_id in instances:
        bucket[cluster_id or UNASSIGNED_CLUSTER_KEY].append(instance_id)
    for cluster_id in OpsClusterModel.objects.values_list('id', flat=True):
        bucket.setdefault(cluster_id, [])
    return bucket


def _write_department_stat(target, instances):
    """重建某天的部门维度统计，返回写入的部门行数。"""
    stat_rows = 0
    links = []
    for department_id, instance_ids in _department_summary(instances).items():
        stat = OpsDailyInstancesStatModel.objects.create(
            stat_date=target,
            department_id=department_id,
            instance_total=len(instance_ids),
            created_by=ACTOR,
            updated_by=ACTOR,
        )
        stat_rows += 1
        links.extend(
            OpsDailyInstancesStatInstanceModel(
                stat=stat, instance_id=instance_id, created_by=ACTOR, updated_by=ACTOR
            )
            for instance_id in instance_ids
        )
    if links:
        OpsDailyInstancesStatInstanceModel.objects.bulk_create(links, batch_size=500)
    return stat_rows


def _write_cluster_stat(target, instances):
    stat_rows = 0
    links = []
    for cluster_key, instance_ids in _cluster_summary(instances).items():
        stat = OpsDailyClusterInstancesStatModel.objects.create(
            stat_date=target,
            # 0 是「未归类」哨兵：集群外键留空，但唯一键仍然有效
            cluster_id=cluster_key or None,
            cluster_key=cluster_key,
            instance_total=len(instance_ids),
            created_by=ACTOR,
            updated_by=ACTOR,
        )
        stat_rows += 1
        links.extend(
            OpsDailyClusterInstancesStatInstanceModel(
                stat=stat, instance_id=instance_id, created_by=ACTOR, updated_by=ACTOR
            )
            for instance_id in instance_ids
        )
    if links:
        OpsDailyClusterInstancesStatInstanceModel.objects.bulk_create(
            links, batch_size=500
        )
    return stat_rows


def run_daily_department_stat(stat_date=None):
    target = target_date(stat_date)
    instances = _instance_snapshot(target)
    with transaction.atomic():
        OpsDailyInstancesStatModel.objects.filter(stat_date=target).delete()
        department_rows = _write_department_stat(target, instances)
    return {
        'stat_date': str(target),
        'department_rows': department_rows,
        'instance_total': len(instances),
    }


def run_daily_cluster_stat(stat_date=None):
    target = target_date(stat_date)
    instances = _instance_snapshot(target)
    with transaction.atomic():
        OpsDailyClusterInstancesStatModel.objects.filter(stat_date=target).delete()
        cluster_rows = _write_cluster_stat(target, instances)
    return {
        'stat_date': str(target),

        'cluster_rows': cluster_rows,
        'instance_total': len(instances),
    }


def run_daily_instance_stat(stat_date=None):
    target = target_date(stat_date)
    instances = _instance_snapshot(target)
    with transaction.atomic():
        OpsDailyInstancesStatModel.objects.filter(stat_date=target).delete()
        OpsDailyClusterInstancesStatModel.objects.filter(stat_date=target).delete()
        department_rows = _write_department_stat(target, instances)
        cluster_rows = _write_cluster_stat(target, instances)
    return {
        'stat_date': str(target),
        'instance_total': len(instances),
        'department_rows': department_rows,
        'cluster_rows': cluster_rows,
    }
