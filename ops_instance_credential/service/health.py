"""健康度阈值判定：后端只负责取数，判定口径集中在这里。

指标口径：
- 连接占用率 = 已用连接 / max_connections。这是“还能不能再借一条连接”的直接度量。
- 活跃执行数 = MySQL Threads_running / PG 非 idle 会话。这是“库现在忙不忙”的代理指标。
  数据库内部拿不到宿主 CPU 使用率（MySQL/PG 都没有稳定 SQL 口径），
  所以用活跃执行数代替 CPU：它高说明请求在排队，此时去抢连接只会火上浇油。
"""

from ops_instance_credential.service.policy import get_policy
from ops_instance_credential.service.remote.base import HealthResult


def evaluate(connected, running, max_connections, policy=None, extra=None):
    """按阈值给出是否放行。连接数为 None 表示取不到，按放行处理并留痕。"""
    policy = policy or get_policy()
    metrics = {"connected": connected, "running": running,
               "max_connections": max_connections}
    if extra:
        metrics.update(extra)

    if connected is None or not max_connections:
        return HealthResult(ok=True, reason="取不到连接数，跳过健康判定", metrics=metrics)

    pct = policy.health_max_conn_pct
    if pct > 0:
        usage = round(connected * 100.0 / max(1, max_connections), 1)
        metrics["conn_pct"] = usage
        if usage >= pct:
            return HealthResult(
                ok=False,
                reason=f"连接数 {connected}/{max_connections}（{usage}%）已达阈值 {pct}%",
                metrics=metrics,
            )

    limit = policy.health_max_running
    if limit > 0 and running is not None and running >= limit:
        return HealthResult(
            ok=False,
            reason=f"活跃执行数 {running} 已达阈值 {limit}",
            metrics=metrics,
        )

    return HealthResult(ok=True, metrics=metrics)
