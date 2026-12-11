import asyncio
import socket
import time

from django.utils import timezone

from common.models.bussiness_models import InstanceStatus

DEFAULT_TIMEOUT = 3.0
MAX_TIMEOUT = 5.0


async def check_single_port(host, port, timeout=DEFAULT_TIMEOUT):
    """
        探活单个 TCP 端口，返回统一结构（含错误码）。
        不可达不是异常，统一用 is_reachable=False + error_code 表达，便于批量统计。
    """
    result = {
        "host": host,
        "port": port,
        "status": InstanceStatus.OFFLINE,
        "is_reachable": False,
        "latency_ms": None,
        "time": 0,
        "error_code": "",
        "error_msg": "",
    }

    if not host or not port:
        result.update(error_code="INVALID_TARGET", error_msg="缺少 host 或 port")
        return result

    started = time.perf_counter()
    # (error_code, error_msg) 暂存最近一次失败，重试耗尽后统一落到 result
    last_error = ("OS_ERROR", f"{host}:{port} 探测失败")


    try:
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(host, int(port)), timeout=timeout
        )
        writer.close()
        try:
            await writer.wait_closed()
        except Exception:
            # 关闭阶段的异常不影响本次连通性结论
            pass

        # 连上即结论确定，立即返回，不再重试
        latency_ms = max(int(round((time.perf_counter() - started) * 1000)), 0)
        result.update(
            status=InstanceStatus.ONLINE,
            is_reachable=True,
            latency_ms=latency_ms,
            time=latency_ms,
        )
        return result
    except asyncio.TimeoutError:
        last_error = ("TIMEOUT", f"连接 {host}:{port} 超时（{timeout}s）")
    except socket.gaierror as exc:
        # 域名解析失败是确定性结果，直接返回
        result.update(error_code="DNS_ERROR", error_msg=f"域名解析失败：{exc}"[:255])
        return result
    except ConnectionRefusedError:
        # 端口关闭是确定性结果，直接返回
        result.update(error_code="CONN_REFUSED", error_msg=f"{host}:{port} 拒绝连接")
        return result
    except OSError as exc:
        last_error = ("OS_ERROR", str(exc)[:255])

    result.update(error_code=last_error[0], error_msg=last_error[1])
    return result


async def batch_check_targets(targets, concurrency=500, timeout=DEFAULT_TIMEOUT):
    """批量高并发探测。

    targets: 包含 (host, port) 的列表
    concurrency: 最大并发数
    """
    sem = asyncio.Semaphore(concurrency)

    async def bounded_check(host, port):
        async with sem:
            started = time.perf_counter()
            result = await check_single_port(host, port, timeout)
            result["time"] = round((time.perf_counter() - started) * 1000, 2)
            return result

    tasks = [bounded_check(host, port) for host, port in targets]
    return await asyncio.gather(*tasks)


def tcp_probe(host, port, timeout=DEFAULT_TIMEOUT):
    """同步探测入口：返回可直接写入 OpsInstanceProbeLogModel 的字段。"""
    if not host or not port:
        return {
            "probe_time": timezone.now(),
            "is_reachable": False,
            "latency_ms": None,
            "error_code": "INVALID_TARGET",
            "error_msg": "实例缺少 host 或 port",
        }

    timeout = min(max(float(timeout), 0.1), MAX_TIMEOUT)
    result = asyncio.run(check_single_port(host, int(port), timeout))
    return {
        "probe_time": timezone.now(),
        "is_reachable": result["is_reachable"],
        "latency_ms": result["latency_ms"],
        "error_code": result["error_code"],
        "error_msg": result["error_msg"][:255],
    }
