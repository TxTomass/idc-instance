"""配置中心联动：改密成功后把新口令推给外部。

设计约束：
1. 只在事务外调用——里面是 HTTP 往返，不能让它占着行锁；
2. 推送失败不影响轮换结论：口令已经改成功了，推送失败只记 webhook_error，
   由人工或后续重推处理（凭证本身仍是 success）；
3. 口令是明文，绝不写日志、绝不放异常信息里；
4. 未配置 ROTATE_WEBHOOK_URL 时静默跳过，本地开发不需要外部依赖。

契约（POST JSON）：
    Authorization: Bearer <ROTATE_WEBHOOK_TOKEN>
    {
      "event": "credential.rotated",
      "rotate_log_id": 123,
      "instance_id": 1,
      "db_type": "mysql",
      "host": "10.0.0.1",
      "port": 3306,
      "username": "app_user",
      "password": "<新口令明文>",
      "old_password_expires_at": "2026-12-11T10:00:00+08:00",
      "rotated_at": "2026-12-10T22:00:00+08:00"
    }
"""

import json
import logging
import time
import urllib.error
import urllib.request

from django.conf import settings
from django.utils import timezone

logger = logging.getLogger(__name__)


def _config():
    return (
        (getattr(settings, "ROTATE_WEBHOOK_URL", "") or "").strip(),
        (getattr(settings, "ROTATE_WEBHOOK_TOKEN", "") or "").strip(),
        int(getattr(settings, "ROTATE_WEBHOOK_TIMEOUT", 5)),
        int(getattr(settings, "ROTATE_WEBHOOK_RETRIES", 2)),
    )


def _post(url, token, payload, timeout, retries):
    """返回 (ok, error)。error 只描述状态码/异常类型，不含请求体。"""
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {"Content-Type": "application/json; charset=utf-8"}
    if token:
        headers["Authorization"] = f"Bearer {token}"

    last_error = ""
    for attempt in range(max(0, retries) + 1):
        req = urllib.request.Request(url, data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                if 200 <= resp.status < 300:
                    return True, ""
                last_error = f"HTTP {resp.status}"
        except urllib.error.HTTPError as exc:
            last_error = f"HTTP {exc.code}"
            # 4xx 是契约/鉴权问题，重试没有意义
            if 400 <= exc.code < 500:
                return False, last_error
        except Exception as exc:
            last_error = f"{type(exc).__name__}: {exc}"
        if attempt < retries:
            time.sleep(0.5 * (attempt + 1))
    return False, last_error[:250]


def push_rotated_credential(credential, log, new_plain, expires_at=None):
    """推送一次改密结果。返回 {"sent": bool, "skipped": bool, "error": str}。"""
    url, token, timeout, retries = _config()
    if not url:
        return {"sent": False, "skipped": True, "error": ""}
    if not new_plain:
        return {"sent": False, "skipped": False, "error": "缺少新口令明文，未推送"}

    if url.startswith("http://"):
        logger.warning("配置中心地址未启用 HTTPS，口令将以明文传输：%s", url)

    instance = getattr(credential, "instance", None)
    payload = {
        "event": "credential.rotated",
        "rotate_log_id": log.pk if log else None,
        "instance_id": credential.instance_id,
        "db_type": getattr(instance, "db_type", ""),
        "host": getattr(instance, "host", ""),
        "port": getattr(instance, "port", None),
        "username": credential.db_username,
        "password": new_plain,
        "old_password_expires_at": _iso(expires_at),
        "rotated_at": _iso(timezone.now()),
    }

    ok, error = _post(url, token, payload, timeout, retries)
    if ok:
        logger.info(
            "已推送配置中心 credential=%s instance=%s",
            credential.pk, credential.instance_id,
        )
    else:
        logger.warning(
            "推送配置中心失败 credential=%s：%s", credential.pk, error
        )
    return {"sent": ok, "skipped": False, "error": error}


def _iso(value):
    if not value:
        return None
    try:
        return value.isoformat()
    except AttributeError:
        return str(value)
