from django.db import models
from django.utils import timezone

from common.models.base_models import BaseModel
from ops_db_instance.models import OpsDbInstanceModel


class OpsInstanceProbeLogModel(BaseModel):
    """TCP 探测记录表：保留原始探测明细，实例删除时明细随之清理。"""

    instance = models.ForeignKey(
        OpsDbInstanceModel,
        on_delete=models.CASCADE,
        related_name="probe_logs",
        # 探测日志的存在前提是「探测了某个实例」，没有实例的记录没有业务含义。
        # 三个真实写入路径（探测动作 / 周期任务 / 历史造数）都带 instance，
        # 因此收紧为必填，堵住通用 CRUD 补录空值、以及历史脏数据的口子。
        null=False,
        blank=False,
        verbose_name="实例",
    )

    probe_time = models.DateTimeField("探测时间", default=timezone.now, db_index=True)
    is_reachable = models.BooleanField("是否可达", default=False)
    latency_ms = models.PositiveIntegerField("延迟(毫秒)", null=True, blank=True)
    error_code = models.CharField("错误码", max_length=32, blank=True, default="")
    error_msg = models.CharField("错误信息", max_length=255, blank=True, default="")

    class Meta:
        db_table = "ops_instance_probe_log"
        verbose_name = "TCP探测记录表"
        verbose_name_plural = "TCP探测记录表"
        ordering = ["-probe_time"]
        indexes = [
            models.Index(fields=["instance", "-probe_time"], name="idx_probelog_instance_time"),
        ]

    def __str__(self):
        target = str(self.instance) if self.instance_id else "无实例"
        return f"{target} - {'可达' if self.is_reachable else '不可达'}"
