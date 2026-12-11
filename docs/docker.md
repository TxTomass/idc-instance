# 容器化部署

## 拓扑

| 服务 | 容器 | 端口（宿主） | 说明 |
| --- | --- | --- | --- |
| `mysql-main` | `ops-mysql-main` | 3307 | 业务库，唯一数据源 |
| `mysql-order-1/2` | `ops-demo-mysql-order-*` | 3311 / 3312 | 演示实例：订单库主/从 |
| `mysql-pay-1` | `ops-demo-mysql-pay-1` | 3313 | 演示实例：支付库 |
| `mysql-test-1` | `ops-demo-mysql-test-1` | 3321 | 演示实例：测试库 |
| `pg-report-1/2` | `ops-demo-pg-report-*` | 5433 / 5434 | 演示实例：报表库主/从 |
| `pg-test-1` | `ops-demo-pg-test-1` | 5435 | 演示实例：报表测试库 |
| `redis` | `ops-redis` | 6380 | Celery broker + result backend |
| `web` | `ops-web` | 8000 | gunicorn；`MIGRATE=1` 负责迁移 |
| `worker` | `ops-celery-worker` | - | 消费 `default,probe` 两个队列 |
| `beat` | `ops-celery-beat` | - | 6 条周期任务 |
| `flower` | `ops-celery-flower` | 5555 | 可选，`--profile monitor` |

## 启动

```bash
cp .env.example .env
docker compose up -d --build
docker compose logs -f web      # 等库 -> 迁移 -> gunicorn
```

首次启动会创建 `ops-mysql-main` 并执行 `manage.py migrate`；此时没有超级用户：

```bash
docker compose exec web python manage.py createsuperuser
```

## 环境变量

| 变量 | 默认 | 说明 |
| --- | --- | --- |
| `HOST_IP` | `192.168.56.101` | 端口发布绑定地址；本机 Docker 建议改 `0.0.0.0` |
| `DEMO_DB_HOST` | 同 `HOST_IP` | 演示实例在库里的地址（探测目标） |
| `DJANGO_DEBUG` | `1` | 生产必须设 `0` |
| `DJANGO_SECRET_KEY` | 空 | 空则开发模式自动生成到 `.dev/secrets.json` |
| `FIELD_ENCRYPTION_KEY` | 空 | 敏感字段主密钥；生产必填 |
| `LEGACY_SECRET_KEY` | 空 | 仅 v1 历史密文迁移期需要 |
| `MYSQL_*` | 见 `.env.example` | 业务库连接 |
| `ROTATE_*` | 见 `docs/password-rotation.md` | 轮换策略 |

密钥在 `web` / `worker` / `beat` 之间通过命名卷 `app-secrets`（挂载到 `/app/.dev`）共享，
保证多容器读到同一份；生产建议改为 Docker secret 或 KMS 注入。

## 常见问题

- **端口绑定失败**：`HOST_IP=192.168.56.101` 在 Windows 本机通常不存在，改成 `0.0.0.0`，
  并把 `DEMO_DB_HOST` 改成 `192.168.56.1` 或 `host.docker.internal`。
- **探测全部不可达**：演示实例地址写的是 `HOST_IP`，容器内访问需保证该地址可达；
  也可临时把实例 `host` 改成服务名（如 `mysql-order-1`）。
- **beat 不触发**：检查 Redis 与 `CELERY_BROKER_URL`；beat 状态文件在 `celery-beat-state` 卷。
- **改密失败**：确认实例填了 `admin_user` / `admin_password_enc`，或设置了全局
  `ROTATE_ADMIN_USER` / `ROTATE_ADMIN_PASSWORD`；从库实例需填 `master_host`。
- **容器重启后密文解不开**：主密钥换了。固定 `FIELD_ENCRYPTION_KEY`，或用 `app-secrets` 卷持久化。

## 单独运行 worker / beat

```bash
docker compose up -d worker beat
docker compose exec beat celery -A ops_sql_instance inspect scheduled
```
