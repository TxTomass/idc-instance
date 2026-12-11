# 文档索引

| 文档 | 内容 |
| --- | --- |
| [api.md](api.md) | 接口速查：认证、分页、过滤、各资源路由、探测 / 轮换 / 统计端点、周期任务表 |
| [password-rotation.md](password-rotation.md) | 密码轮换：双密码 / 影子账号、状态机、调度与限流、密钥管理 |
| [docker.md](docker.md) | 容器化：拓扑、端口、环境变量、密钥注入、常见问题 |

## 一分钟上手

```bash
cp .env.example .env          # 密钥可留空，首次启动自动生成到 .dev/secrets.json
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

- 接口统一在 `/api/` 下，**全部需要登录**（Session 或 Basic），匿名请求返回 403。
- 管理后台 `/admin/` 使用同一个 Django 账号。
- 周期任务需要 Redis 与 Celery worker/beat，见 [docker.md](docker.md)。

## 关键约定

- 部门 / 实例是**软删**（`is_deleted + deleted_at`），列表自动过滤；`host:port` 唯一性只和「未删除」记录比较，重新添加同地址实例会**复活原记录**并保留历史关联。
- 每日统计是**日终快照**：00:00 统计「昨天 24:00 仍存在」的实例（按 `created_at` / `deleted_at` 回溯），部门和集群两个维度，没有实例的部门/集群落 0。
- 审计类表（轮换日志、凭证访问审计、请求耗时）接口层**只读**，写入只走系统内部。
