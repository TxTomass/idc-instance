# 密码轮换实现说明

## 数据模型

- `ops_db_instance`：一个实例（`host:port`）。
- `ops_instance_credential`：实例下的账号，**轮换粒度是凭证**，一个实例可以有多个账号，
  各自独立 12 小时周期（`rotate_cycle_hours`）、独立状态与日志。
- `ops_password_rotate_log`：每次轮换一条审计记录，包含旧/新口令密文、状态、重试次数、回滚信息。

`credential.instance` 允许为空（历史脏数据），这类凭证会被扫描直接跳过。

## 轮换模式

| 模式 | 机制 | 适用 |
| --- | --- | --- |
| `dual_password` | MySQL 8.0.22+ `ALTER USER ... RETAIN CURRENT PASSWORD`，新旧口令并存，保留期到期后 `DISCARD OLD PASSWORD` | MySQL 8 |
| `shadow_account` | 建 `xxx_shadow` 账号并复制权限，应用确认后删旧账号、影子账号改名接管 | MySQL / PostgreSQL |

PostgreSQL 没有双密码，`discard_old_password` 返回 `False` 属正常。

## 执行流程（A / B / C 三段）

1. **A 段 `rotation_prepare`**（短事务）：`SELECT ... FOR UPDATE SKIP LOCKED` 锁凭证 →
   校验状态 → 建 `PENDING` 日志 → 凭证置 `ROTATING`。
2. **B 段 `rotation_execute`**（无事务）：目标库健康度检查 → 调后端改密 → 回读验证。
   失败不抛异常，包成 `Outcome` 交给 C 段。
3. **C 段 `rotation_finalize`**（短事务）：按结果写状态、凭证字段、审计；远端回滚在事务外完成。

状态机 `state_machine.transition()` 是唯一写 `log.status` 的入口，非法转移直接抛错。

## 调度与保护

| 机制 | 配置 | 默认 | 说明 |
| --- | --- | --- | --- |
| 周期 | `rotate_cycle_hours` | 12 | 以 `last_rotate_at` 为锚点推进，避免 `now+12h` 漂移 |
| 错峰 | `ROTATE_JITTER_WINDOW_MINUTES` | 120 | beat 每分钟扫，凭证按哈希固定槽位，命中才执行；1000 个同时到期约 8 个/分钟 |
| 并发闸门 | `ROTATE_MAX_CONCURRENT` | 10 | Redis ZSET 分布式信号量，抢不到记 `deferred` |
| 健康检查 | `ROTATE_HEALTH_MAX_CONN_PCT` / `..._RUNNING` | 80 / 0 | 目标库连接占用率或活跃执行数超阈值 → `skipped`，延后一个窗口 |
| 双密码保留 | `ROTATE_DUAL_RETAIN_HOURS` | 12 | 给应用热更新/连接池软驱逐留窗口 |
| 超时收尾 | `ROTATE_SWITCH_TIMEOUT_MINUTES` | 30 | 影子账号超时自动清理并记失败；双密码超时自动提交 |
| 配置中心 | `ROTATE_WEBHOOK_URL` | 空 | 改密成功后 POST 新口令；失败不影响轮换结论 |
| 卡死巡检 | 随 `expire_pending_rotations` | 10 分钟 | 凭证停在 `ROTATING` 但日志无待确认态 → 复位 `FAILED` 并退避 |

> 由于错峰，实际执行时刻会在到期后 0–120 分钟内浮动，属于设计取舍，不是准点 12:00。

## 密钥管理

- 密文字段用 **AES-256-GCM**，主密钥 `FIELD_ENCRYPTION_KEY`（32 字节 urlsafe base64），
  与 `SECRET_KEY` 完全独立。
- 行内 `key_version` 记录算法版本，当前写 v2；v1 是旧实现（`PBKDF2(SECRET_KEY)` 派生），
  迁移期通过 `LEGACY_SECRET_KEY` 解密。
- 换密钥步骤：

  ```bash
  python manage.py reencrypt_secrets --dry-run   # 先看多少行要迁
  python manage.py reencrypt_secrets             # 重加密 v1 -> v2
  # 确认后可从环境里删除 LEGACY_SECRET_KEY
  ```

- 生产环境密钥来自环境变量 / Docker secret / KMS，不写进代码与镜像；
  `DJANGO_DEBUG=0` 时缺失密钥会直接启动失败。
- 口令强度：`secrets.token_urlsafe(24)`（URL-safe，避免引号/反斜杠破坏连接串）。
- 日志里只出现 SHA256 指纹，不出现明文。

## 运维入口

| 操作 | 方式 |
| --- | --- |
| 手动轮换 | `POST /api/credentials/{id}/rotate/`（管理员） |
| 确认应用已切换 | `POST /api/password-rotate-logs/{id}/confirm_app_switched/` 或 `manage.py confirm_app_switched <id>` |
| 查看轮换历史 | `GET /api/password-rotate-logs/`（只读） |
| 轮换覆盖巡检 | beat 每天 08:00 自动执行，或 `python manage.py audit_rotation_coverage [--fail-on-issue]` |
| 巡检卡死 / 超时 | beat 每 10 分钟自动执行 |

## 已知边界

- 轮换只覆盖 `auto_rotate=True` 的凭证；`auto_rotate=False` 的账号需要人工介入。
  若某实例的唯一账号被关掉自动轮换，该实例不会自动改密——这类缺口由每日巡检
  `scheduled_rotation_coverage_audit` 写 ERROR 日志告警（也会报出绑定到已删实例的孤立凭证）。
  预留的 `auto_rotate` 开关是给"确实无法自动改密的外部系统账号"用的，不是常规操作。
- 真改密依赖实例上的 `admin_user` / `admin_password_enc`，或全局
  `ROTATE_ADMIN_USER` / `ROTATE_ADMIN_PASSWORD` 兜底。
- 强制走主库：从库/代理实例需填 `master_host` / `master_port`。
