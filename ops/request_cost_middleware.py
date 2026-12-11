import logging
import time
import uuid

from django.conf import settings
from django.db import connection
from django.urls import Resolver404, resolve
from django.utils.deprecation import MiddlewareMixin

from ops import metrics_writer

logger = logging.getLogger(__name__)

SLOW_THRESHOLD_MS = 500


def get_slow_threshold_ms():
    """当前生效的慢请求阈值。配置非法（非数字/<=0）时回落到默认值，不影响主链路。"""
    try:
        value = int(getattr(settings, "SLOW_REQUEST_THRESHOLD_MS", SLOW_THRESHOLD_MS))
    except (TypeError, ValueError):
        return SLOW_THRESHOLD_MS
    return value if value > 0 else SLOW_THRESHOLD_MS

# 耗时分桶，取值与模型 cost_bucket 的约定一致
BUCKET_LT_10 = "lt10"
BUCKET_10_TO_100 = "10to100"
BUCKET_100_TO_500 = "100to500"
BUCKET_GTE_500 = "gte500"


def get_client_ip(request):
    """获取真实客户端 IP。"""
    x_forwarded_for = request.META.get("HTTP_X_FORWARDED_FOR")
    if x_forwarded_for:
        return x_forwarded_for.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR", "")


def cost_bucket(duration_ms):
    """耗时归桶，供后续按分桶做聚合统计。"""
    if duration_ms < 10:
        return BUCKET_LT_10
    if duration_ms < 100:
        return BUCKET_10_TO_100
    if duration_ms < 500:
        return BUCKET_100_TO_500
    return BUCKET_GTE_500


def get_route_pattern(request):
    """将实际 URL 归一化为路由模板，避免 /api/db-instances/1 与 /api/db-instances/2 被当成两个接口。"""
    try:
        resolver_match = resolve(request.path_info)
    except Resolver404:
        return "__unmatched__"
    except Exception:
        return request.path_info[:255]
    return (
        f"/{resolver_match.route}"
        if hasattr(resolver_match, "route")
        else request.path_info[:255]
    )


def report_metrics(metric_data):
    """
        指标只进本地队列，由后台线程统一投递 Celery。
    """
    metrics_writer.enqueue(metric_data)

    # 便于在终端直接观察请求耗时
    logger.info(
        "API_METRIC | method=%(method)s path=%(route_key)s status=%(status_code)s "
        "duration_ms=%(duration_ms)s bucket=%(cost_bucket)s ip=%(client_ip)s",
        metric_data,
    )


def _sql_query_count(request):
    """当前请求执行的 SQL 条数；非 DEBUG 下 Django 不记录，返回 None。"""
    if not settings.DEBUG:
        return None
    start = getattr(request, "_api_sql_start", None)
    if start is None:
        return None
    try:
        return max(len(connection.queries) - start, 0)
    except Exception:
        return None


class APITimingMiddleware(MiddlewareMixin):
    """接口耗时中间件：计时 -> 归一化路由 -> 交给后台线程落库。"""

    # 不统计的路径前缀（静态资源、健康检查、指标端点） -- 只统计业务接口
    EXCLUDE_PREFIXES = (
        "/static/", "/media/", "/health", "/metrics", "/admin/", "/.well-known/", "/favicon.ico",
    )

    def process_request(self, request):
        # 记录起始时间， 存到 request 中
        request._api_start_time = time.perf_counter()
        # DEBUG 下记录 SQL 计数基线，用于算出本请求的 SQL 条数
        request._api_sql_start = len(connection.queries) if settings.DEBUG else None
        return None

    def process_response(self, request, response):
        start_time = getattr(request, "_api_start_time", None)
        if start_time is None:
            return response

        # 计算耗时
        duration_ms = (time.perf_counter() - start_time) * 1000

        # 过滤 非业务路径
        path = request.path_info
        if any(path.startswith(prefix) for prefix in self.EXCLUDE_PREFIXES):
            return response

        route_key = get_route_pattern(request)
        duration_int = int(round(duration_ms))
        threshold_ms = get_slow_threshold_ms()
        user = getattr(request, "user", None)

        # 字段与 OpsRequestCostLogModel 严格对齐：request 唯一、cost_bucket 必填
        metric_data = {
            "request": str(uuid.uuid4()),
            "method": request.method[:8],
            "path": path[:255],
            "route_key": route_key[:255],
            "client_ip": get_client_ip(request)[:255],
            "user": (
                getattr(user, "id", None)
                if user is not None and getattr(user, "is_authenticated", False)
                else None
            ),
            "status_code": response.status_code,
            "duration_ms": duration_int,
            "cost_bucket": cost_bucket(duration_int),
            # 是否慢是算出来的结果，阈值同时留一份快照
            "is_slow": duration_int >= threshold_ms,
            "slow_threshold_ms": threshold_ms,
            "sql_count": _sql_query_count(request),
        }

        report_metrics(metric_data)

        # 时间调试
        if settings.DEBUG:
            response["X-Response-Time-Ms"] = f"{duration_ms:.2f}"

        return response

    def process_exception(self, request, exception):
        """异常时 统计"""
        start_time = getattr(request, "_api_start_time", None)
        if start_time is None:
            return None

        duration_ms = (time.perf_counter() - start_time) * 1000
        route_key = get_route_pattern(request)

        logger.error(
            "API Exception | method=%s path=%s duration_ms=%.2f error=%s",
            request.method, route_key, duration_ms, str(exception),
        )

        return None
