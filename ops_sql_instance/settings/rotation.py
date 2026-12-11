"""密码轮换策略开关。

所有阈值只在这里读环境变量；业务侧通过
ops_instance_credential.service.policy.get_policy() 取用。
"""

import os

# 管理员凭据优先取实例上的加密字段；留空时用这组环境变量兜底（演示环境）。
ROTATE_ADMIN_USER = os.getenv('ROTATE_ADMIN_USER', '')
ROTATE_ADMIN_PASSWORD = os.getenv('ROTATE_ADMIN_PASSWORD', '')

# 双密码模式改完后是否保留旧口令等 confirm_app_switched 确认。
ROTATE_WAIT_DUAL_CONFIRM = os.getenv('ROTATE_WAIT_DUAL_CONFIRM', '0') in ('1', 'true', 'True')
# 影子账号/双密码等待外部切换的超时分钟数，超时由 beat 收尾。
ROTATE_SWITCH_TIMEOUT_MINUTES = int(os.getenv('ROTATE_SWITCH_TIMEOUT_MINUTES', '30'))
# 一次到期扫描最多处理多少凭证，避免瞬时打满 worker。
ROTATION_SCAN_LIMIT = int(os.getenv('ROTATION_SCAN_LIMIT', '100'))

# --- 错峰：把同一时刻到期的凭证按哈希打散到时间窗口内 ---
# 窗口分钟数：1000 个凭证 / 120 分钟 = 每分钟约 8 个，而不是同一秒涌进来。
# 设为 0 关闭错峰（所有到期凭证在同一轮处理）。
ROTATE_JITTER_WINDOW_MINUTES = int(os.getenv('ROTATE_JITTER_WINDOW_MINUTES', '120'))
# 扫描哈希槽位时最多取多少条到期 id；必须 >= 一个窗口内的到期总量，否则会漏轮。
ROTATE_HASH_SCAN_CAP = int(os.getenv('ROTATE_HASH_SCAN_CAP', '5000'))

# --- 并发限制：跨 worker 的分布式信号量 ---
# 同时连目标库执行改密的执行体上限。峰值连接约等于该值 x 3。
ROTATE_MAX_CONCURRENT = int(os.getenv('ROTATE_MAX_CONCURRENT', '10'))
# 信号量 token 的存活时间（秒）：进程被 kill 时靠它自动释放，避免名额泄漏。
ROTATE_SEMAPHORE_TTL = int(os.getenv('ROTATE_SEMAPHORE_TTL', '300'))
# 拿不到名额时的等待秒数；0 表示立即跳过，等下一个错峰时段。
ROTATE_SEMAPHORE_WAIT = int(os.getenv('ROTATE_SEMAPHORE_WAIT', '0'))

# --- 健康度前置检查：目标库太忙就跳过本轮 ---
# 已用连接 / max_connections 的百分比阈值，超过则跳过；0 表示不检查。
ROTATE_HEALTH_MAX_CONN_PCT = int(os.getenv('ROTATE_HEALTH_MAX_CONN_PCT', '80'))
# 活跃执行线程数阈值（MySQL Threads_running / PG active 会话），0 表示不检查。
ROTATE_HEALTH_MAX_RUNNING = int(os.getenv('ROTATE_HEALTH_MAX_RUNNING', '0'))

# --- 双密码保留期：旧口令在库端存活时长 ---
# 改密成功后旧口令继续可登录，给应用热更新 + 连接池软驱逐留窗口；到期由 beat 回收。
ROTATE_DUAL_RETAIN_HOURS = int(os.getenv('ROTATE_DUAL_RETAIN_HOURS', '12'))

# --- 配置中心联动：改密成功后推送新密码 ---
# 留空则只落库不推送。契约：POST JSON，Authorization: Bearer <token>。
ROTATE_WEBHOOK_URL = os.getenv('ROTATE_WEBHOOK_URL', '')
ROTATE_WEBHOOK_TOKEN = os.getenv('ROTATE_WEBHOOK_TOKEN', '')
ROTATE_WEBHOOK_TIMEOUT = int(os.getenv('ROTATE_WEBHOOK_TIMEOUT', '5'))
ROTATE_WEBHOOK_RETRIES = int(os.getenv('ROTATE_WEBHOOK_RETRIES', '2'))
