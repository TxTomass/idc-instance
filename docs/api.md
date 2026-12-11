# 数据库实例管理系统 · 接口文档

> 对应题面 5 条要求，逐接口给出 `curl` 示例。
> Base URL：`http://127.0.0.1:8000`；所有接口都在 `/api/` 下。

## 目录

| 题面要求 | 接口章节 |
| --- | --- |
| 1. 实例 / 集群 / 部门模型 | [部门](#1-部门)、[集群](#2-集群)、[数据库实例](#3-数据库实例) |
| 2. 增删改查 + TCP 探测 | 上述 CRUD + [TCP 探测](#1-发起探测)、[探测记录](#2-探测记录) |
| 3. 12h 轮换密码并加密记录 | [实例凭证](#1-实例凭证)、[手动轮换](#2-手动轮换)、[轮换日志](#3-轮换日志)、[确认应用切换](#4-确认应用切换) |
| 4. 每天 00:00 按部门/集群统计 | [部门维度统计](#1-部门维度统计)、[集群维度统计](#2-集群维度统计) |
| 5. 中间件统计请求耗时 | [请求耗时日志](#5-请求耗时日志) |
| 附：凭证访问审计 | [访问审计](#6-凭证访问审计) |

---

## 通用约定

### 认证

所有接口**都需要登录**，支持两种方式：

- Basic 认证（curl 用 `-u 用户名:密码`）
- Session 认证（先登录 `/admin/`）

未登录：Session 方式返回 `403`，Basic 方式返回 `401`。
账号用 `python manage.py createsuperuser` 创建，示例账号 `admin / admin123`。

> 生产环境必须走 HTTPS：Basic 认证在 HTTP 下等同于明文密码。

### 分页 / 搜索 / 过滤

| 参数 | 说明 | 示例 |
| --- | --- | --- |
| `page` | 页码，默认每页 20 条 | `?page=2` |
| `search` | 模糊搜索（各资源搜索字段不同） | `?search=10.0.0` |
| `name` | 有 `name` 字段的资源支持名称过滤 | `?name=订单` |

列表响应统一为：

```json
{
  "count": 0,
  "next": null,
  "previous": null,
  "results": []
}
```

`results` 数组元素的结构见各资源的响应示例。

### 状态码

| 状态码 | 含义 |
| --- | --- |
| `200` | 查询 / 更新 / 触发成功 |
| `201` | 创建成功（探测不可达也返回 201） |
| `204` | 删除成功（软删或物理删） |
| `400` | 参数错误、外键约束（`PROTECT`/`RESTRICT`）、业务校验失败 |
| `401` / `403` | 未登录 / 无权限 |
| `404` | 不存在或已软删 |
| `405` | 只读资源收到 `PUT` / `PATCH` / `DELETE` |

错误响应形如：

```json
{"detail": "存在关联记录（on_delete=PROTECT/RESTRICT），请先处理关联数据再删除"}
```

字段级错误：

```json
{"host": ["该 host:port 已存在"]}
```

---

# 一、需求 1：部门 / 集群 / 实例

## 1. 部门

资源：`/api/departments/`，模型 `ops_department`。

### 1.1 部门列表

```bash
curl -u admin:admin123 "http://127.0.0.1:8000/api/departments/?page=1&search=运维"
```

响应：

```json
{
  "count": 1,
  "next": null,
  "previous": null,
  "results": [
    {
      "id": 1,
      "dept_code": "DEVOPS",
      "name": "运维开发部",
      "leader": 1,
      "leader_name": "admin",
      "sort_order": 0,
      "description": "",
      "is_deleted": false,
      "deleted_at": null,
      "deleted_by": "",
      "created_at": "2026-12-11T02:00:00Z",
      "created_by": "admin",
      "updated_at": "2026-12-11T02:00:00Z",
      "updated_by": "admin"
    }
  ]
}
```

### 1.2 新建部门

`leader` 必传，可以是 `null`；`dept_code` 全局唯一。

```bash
curl -u admin:admin123 -X POST http://127.0.0.1:8000/api/departments/ \
  -H "Content-Type: application/json" \
  -d '{"dept_code":"DEVOPS","name":"运维开发部","leader":1,
       "sort_order":0,"description":"负责数据库平台","created_by":"admin"}'
```

响应 `201`，body 为新建对象（字段同上）。

### 1.3 部门详情

```bash
curl -u admin:admin123 http://127.0.0.1:8000/api/departments/1/
```

### 1.4 部分更新

```bash
curl -u admin:admin123 -X PATCH http://127.0.0.1:8000/api/departments/1/ \
  -H "Content-Type: application/json" \
  -d '{"name":"运维平台部","updated_by":"admin"}'
```

### 1.5 删除（软删）

```bash
curl -u admin:admin123 -X DELETE http://127.0.0.1:8000/api/departments/1/
```

返回 `204`；库中置 `is_deleted=true`，记录 `deleted_at` / `deleted_by`。
部门走**软删**，不会级联删除集群；删除后列表默认不再返回该部门。

---

## 2. 集群

资源：`/api/clusters/`，模型 `ops_cluster`。

### 2.1 集群列表

```bash
curl -u admin:admin123 "http://127.0.0.1:8000/api/clusters/?search=订单&page=1"
```

响应：

```json
{
  "count": 1,
  "next": null,
  "previous": null,
  "results": [
    {
      "id": 2,
      "name": "订单主集群",
      "db_type": "mysql",
      "db_version": "8.0",
      "department": 1,
      "department_name": "运维开发部",
      "description": "",
      "created_at": "2026-12-11T02:00:00Z",
      "created_by": "admin",
      "updated_at": "2026-12-11T02:00:00Z",
      "updated_by": "admin"
    }
  ]
}
```

### 2.2 新建集群

`name` 唯一；`department` 可空。

```bash
curl -u admin:admin123 -X POST http://127.0.0.1:8000/api/clusters/ \
  -H "Content-Type: application/json" \
  -d '{"name":"订单主集群","db_type":"mysql","db_version":"8.0",
       "department":1,"description":"订单库主从","created_by":"admin"}'
```

### 2.3 集群详情

```bash
curl -u admin:admin123 http://127.0.0.1:8000/api/clusters/2/
```

### 2.4 部分更新

```bash
curl -u admin:admin123 -X PATCH http://127.0.0.1:8000/api/clusters/2/ \
  -H "Content-Type: application/json" \
  -d '{"department":1,"updated_by":"admin"}'
```

### 2.5 删除

```bash
curl -u admin:admin123 -X DELETE http://127.0.0.1:8000/api/clusters/2/
```

返回 `204`；集群下有实例时返回 `400`（`RESTRICT`）。

---

## 3. 数据库实例

资源：`/api/db-instances/`，模型 `ops_db_instance`。

字段速查：

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `department` | 是 | 部门 id（实例必须归属部门） |
| `cluster` | 否 | 集群 id，允许为空（实例可不归属集群） |
| `host` / `port` | 是 | `host+port` 在未删除记录中唯一 |
| `db_type` | 否 | `mysql`（默认）/ `postgresql` |
| `db_role` | 否 | `master`（默认）/ `slave` / `proxy` |
| `status` | 否 | `online` / `offline` / `unknown`（默认）/ `maintenance` |
| `admin_user` / `admin_password_enc` | 否 | 真改密用的管理账号；密码只写不回显 |
| `master_host` / `master_port` | 否 | 从库/代理改密时打到主库 |

### 3.1 实例列表

```bash
curl -u admin:admin123 "http://127.0.0.1:8000/api/db-instances/?search=10.0.0&page=1"
```

响应：

```json
{
  "count": 1,
  "next": null,
  "previous": null,
  "results": [
    {
      "id": 1,
      "cluster": 2,
      "cluster_name": "订单主集群",
      "department": 1,
      "department_name": "运维开发部",
      "host": "10.0.0.8",
      "port": 3306,
      "db_type": "mysql",
      "db_type_display": "MySQL",
      "db_role": "master",
      "db_role_display": "主库",
      "status": "online",
      "status_display": "在线",
      "admin_user": "root",
      "has_admin_password": true,
      "admin_key_version": 2,
      "master_host": "",
      "master_port": 3306,
      "last_probe_at": "2026-12-11T02:30:00Z",
      "last_probe_result": true,
      "description": "",
      "is_deleted": false,
      "deleted_at": null,
      "deleted_by": "",
      "created_at": "2026-12-11T02:00:00Z",
      "created_by": "admin",
      "updated_at": "2026-12-11T02:30:00Z",
      "updated_by": "admin"
    }
  ]
}
```

### 3.2 新建实例

```bash
curl -u admin:admin123 -X POST http://127.0.0.1:8000/api/db-instances/ \
  -H "Content-Type: application/json" \
  -d '{"department": 1, "cluster": 2, "host": "10.0.0.8", "port": 3306,
       "db_type": "mysql", "db_role": "master", "created_by": "admin"}'
```

响应 `201`。两个特殊行为：

- 同 `host:port` 之前被**软删**过：会**复活原记录**（复用原 id，保留凭证/探测/轮换历史），仍返回 `201`；
- 同 `host:port` 存在**未删除**记录：返回 `400`，`{"host": ["该 host:port 已存在"]}`。

带管理账号的写法（密码会被 AES-256-GCM 加密后落库）：

```bash
curl -u admin:admin123 -X POST http://127.0.0.1:8000/api/db-instances/ \
  -H "Content-Type: application/json" \
  -d '{"department": 1, "host": "10.0.0.9", "port": 3306, "db_type": "mysql",
       "admin_user": "root", "admin_password_enc": "root@123456", "created_by": "admin"}'
```

### 3.3 实例详情

```bash
curl -u admin:admin123 http://127.0.0.1:8000/api/db-instances/1/
```

### 3.4 部分更新

```bash
curl -u admin:admin123 -X PATCH http://127.0.0.1:8000/api/db-instances/1/ \
  -H "Content-Type: application/json" \
  -d '{"status":"maintenance","description":"割接中","updated_by":"admin"}'
```

### 3.5 全量更新（PUT）

`PUT` 与 `PATCH` 同路由，语义为全量更新；未传的可选字段保持原值（等价于逐字段覆盖）。
其余资源的更新接口同理，下文不再重复。

```bash
curl -u admin:admin123 -X PUT http://127.0.0.1:8000/api/db-instances/1/ \
  -H "Content-Type: application/json" \
  -d '{"department":1,"cluster":2,"host":"10.0.0.8","port":3306,
       "db_type":"mysql","db_role":"master","status":"online",
       "description":"订单主库","updated_by":"admin"}'
```

### 3.6 删除（软删）

```bash
curl -u admin:admin123 -X DELETE http://127.0.0.1:8000/api/db-instances/1/
```

返回 `204`；实例置 `is_deleted=true`。实例下有凭证时按模型是 `CASCADE`，
但软删不会触发级联，凭证保留，重新添加同地址实例即可继续使用。

---

# 二、需求 2：TCP 端口探测

## 1. 发起探测

`POST /api/probe-logs/probe/`：对指定实例的 `host:port` 发起一次 TCP 连接探测，并写一条探测记录。

```bash
curl -u admin:admin123 -X POST http://127.0.0.1:8000/api/probe-logs/probe/ \
  -H "Content-Type: application/json" \
  -d '{"instance": 1, "timeout": 3}'
```

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `instance` | 是 | 实例 id；已软删实例返回 `400` |
| `timeout` | 否 | 连接超时秒数，默认 3，范围 0.1–5 |

响应 `201`：

```json
{
  "id": 12,
  "instance": 1,
  "instance_label": "10.0.0.8:3306",
  "probe_time": "2026-12-11T02:31:00Z",
  "is_reachable": true,
  "latency_ms": 7,
  "error_code": "",
  "error_msg": "",
  "created_at": "2026-12-11T02:31:00Z",
  "created_by": "admin",
  "updated_at": "2026-12-11T02:31:00Z",
  "updated_by": ""
}
```

不可达**不是**接口错误，同样返回 `201`：

```json
{
  "id": 13,
  "instance": 1,
  "instance_label": "10.0.0.8:3306",
  "probe_time": "2026-12-11T02:32:00Z",
  "is_reachable": false,
  "latency_ms": null,
  "error_code": "CONN_REFUSED",
  "error_msg": "10.0.0.8:3306 拒绝连接"
}
```

`error_code`：`TIMEOUT` / `CONN_REFUSED` / `DNS_ERROR` / `OS_ERROR` / `INVALID_TARGET`。

副作用：回写实例的 `last_probe_at` / `last_probe_result` / `status`。
注意这是同步调用，最长占用一个 web worker `timeout` 秒；批量探活走周期任务（每 5 分钟）。

## 2. 探测记录

### 2.1 记录列表

```bash
curl -u admin:admin123 "http://127.0.0.1:8000/api/probe-logs/?search=10.0.0.8&page=1"
```

响应：

```json
{
  "count": 2,
  "next": null,
  "previous": null,
  "results": [
    {
      "id": 13,
      "instance": 1,
      "instance_label": "10.0.0.8:3306",
      "probe_time": "2026-12-11T02:32:00Z",
      "is_reachable": false,
      "latency_ms": null,
      "error_code": "CONN_REFUSED",
      "error_msg": "10.0.0.8:3306 拒绝连接",
      "created_at": "2026-12-11T02:32:00Z",
      "created_by": "admin",
      "updated_at": "2026-12-11T02:32:00Z",
      "updated_by": ""
    }
  ]
}
```

### 2.2 记录详情

```bash
curl -u admin:admin123 http://127.0.0.1:8000/api/probe-logs/13/
```

### 2.3 补录探测记录（可选）

```bash
curl -u admin:admin123 -X POST http://127.0.0.1:8000/api/probe-logs/ \
  -H "Content-Type: application/json" \
  -d '{"instance":1,"is_reachable":true,"latency_ms":5,"created_by":"admin"}'
```

> 正常探测请用 `/probe/`，补录只用于导入历史数据。

---

# 三、需求 3：账号密码维护与 12h 轮换

## 1. 实例凭证

资源：`/api/credentials/`，模型 `ops_instance_credential`。
一个实例可以有多个账号，**每个账号独立按 `rotate_cycle_hours`（默认 12）轮换**。

字段速查：

| 字段 | 说明 |
| --- | --- |
| `instance` | 实例 id；为空表示孤立凭证（不会自动轮换） |
| `db_username` | 数据库账号，`instance + db_username` 唯一 |
| `password_enc` | **只写**：可传明文或 base64，落库前 AES-256-GCM 加密，读取永不回显 |
| `has_password` | 只读，是否已设置密码 |
| `account_type` | 当前只有 `ops` |
| `auto_rotate` | 是否参与自动轮换，默认 `true`；设为 `false` 会被每日巡检告警 |
| `rotate_mode` | `dual_password`（默认）/ `shadow_account` |
| `rotate_cycle_hours` | 轮换周期，默认 12 |
| `rotate_status` | `idle` / `rotating` / `success` / `failed` |

### 1.1 凭证列表

```bash
curl -u admin:admin123 "http://127.0.0.1:8000/api/credentials/?search=app_user&page=1"
```

响应：

```json
{
  "count": 1,
  "next": null,
  "previous": null,
  "results": [
    {
      "id": 1,
      "instance": 1,
      "instance_label": "10.0.0.8:3306",
      "db_username": "app_user",
      "has_password": true,
      "key_version": 2,
      "account_type": "ops",
      "account_type_display": "运维管理员",
      "auto_rotate": true,
      "rotate_mode": "dual_password",
      "rotate_mode_display": "双密码过渡",
      "rotate_cycle_hours": 12,
      "last_rotate_at": "2026-12-11T00:00:00Z",
      "next_rotate_at": "2026-12-11T12:00:00Z",
      "rotate_count": 8,
      "rotate_status": "success",
      "rotate_status_display": "成功",
      "description": "",
      "created_at": "2026-12-10T02:00:00Z",
      "created_by": "admin",
      "updated_at": "2026-12-11T00:00:00Z",
      "updated_by": "system"
    }
  ]
}
```

### 1.2 新建凭证

```bash
curl -u admin:admin123 -X POST http://127.0.0.1:8000/api/credentials/ \
  -H "Content-Type: application/json" \
  -d '{"instance":1,"db_username":"app_user","password_enc":"Init@123456",
       "auto_rotate":true,"rotate_mode":"dual_password","rotate_cycle_hours":12,
       "created_by":"admin"}'
```

响应 `201`，**不会返回密码**，只返回 `"has_password": true`。

### 1.3 凭证详情

```bash
curl -u admin:admin123 http://127.0.0.1:8000/api/credentials/1/
```

### 1.4 修改凭证（如改周期 / 关自动轮换 / 换密码）

```bash
curl -u admin:admin123 -X PATCH http://127.0.0.1:8000/api/credentials/1/ \
  -H "Content-Type: application/json" \
  -d '{"rotate_cycle_hours":24,"password_enc":"New@123456","updated_by":"admin"}'
```

### 1.5 删除凭证

```bash
curl -u admin:admin123 -X DELETE http://127.0.0.1:8000/api/credentials/1/
```

返回 `204`；按外键配置，关联的轮换日志会级联删除。

## 2. 手动轮换

`POST /api/credentials/{id}/rotate/`：立即对某账号执行一次轮换（需要管理员账号）。

```bash
curl -u admin:admin123 -X POST http://127.0.0.1:8000/api/credentials/1/rotate/ \
  -H "Content-Type: application/json" \
  -d '{"force": false}'
```

| 字段 | 说明 |
| --- | --- |
| `force` | `true` 可绕过 `auto_rotate=false`；默认 `false` |

响应 `201`，body 为新建的轮换日志（字段见下）；失败返回 `400` 与原因：

```json
{"detail": "该凭证正在轮换中，已跳过"}
```

## 3. 轮换日志

资源：`/api/password-rotate-logs/`，**只读**（`PUT` / `PATCH` / `DELETE` 返回 `405`）。

### 3.1 日志列表

```bash
curl -u admin:admin123 "http://127.0.0.1:8000/api/password-rotate-logs/?search=app_user&page=1"
```

响应：

```json
{
  "count": 1,
  "next": null,
  "previous": null,
  "results": [
    {
      "id": 12,
      "credential": 1,
      "credential_label": "10.0.0.8:3306/app_user",
      "instance": 1,
      "db_username": "app_user",
      "shadow_username": "",
      "old_password_hash": "…",
      "new_password_hash": "…",
      "status": "committed",
      "status_display": "轮换完成",
      "trigger_type": "cron",
      "trigger_type_display": "定时触发",
      "operator": "celery-beat",
      "error_msg": "",
      "retry_count": 0,
      "started_at": "2026-12-11T00:00:00Z",
      "finished_at": "2026-12-11T00:00:03Z",
      "rollback_at": null,
      "rollback_by": "",
      "rollback_reason": "",
      "created_at": "2026-12-11T00:00:00Z",
      "created_by": "",
      "updated_at": "2026-12-11T00:00:03Z",
      "updated_by": ""
    }
  ]
}
```

`old_password_enc` / `new_password_enc` 是只写字段，列表中不出现。

### 3.2 日志详情

```bash
curl -u admin:admin123 http://127.0.0.1:8000/api/password-rotate-logs/12/
```

### 3.3 验证只读

```bash
curl -u admin:admin123 -X DELETE http://127.0.0.1:8000/api/password-rotate-logs/12/
```

返回 `405`，审计记录不可改、不可删。

## 4. 确认应用切换

影子账号模式或开了 `ROTATE_WAIT_DUAL_CONFIRM` 时，改密后要等应用切到新口令再确认；
超时由 beat 自动收尾。

```bash
curl -u admin:admin123 -X POST \
  http://127.0.0.1:8000/api/password-rotate-logs/12/confirm_app_switched/
```

响应 `200`，body 为更新后的日志；已提交的日志幂等返回成功。

---

# 四、需求 4：每日实例数量统计

每天 00:00 由 Celery beat 统计**昨天 24:00 仍存在**的实例（按 `created_at` / `deleted_at` 回溯），
部门、集群两个维度各写一张表；同一日期重跑先删后写，幂等。

## 1. 部门维度统计

### 1.1 统计列表

```bash
curl -u admin:admin123 "http://127.0.0.1:8000/api/daily-stats/?search=运维&page=1"
```

响应：

```json
{
  "count": 1,
  "next": null,
  "previous": null,
  "results": [
    {
      "id": 3,
      "stat_date": "2026-12-10",
      "department": 1,
      "department_name": "运维开发部",
      "instance_total": 4,
      "instance_ids": [1, 2, 3, 4],
      "created_at": "2026-12-11T00:00:00Z",
      "created_by": "daily-stat",
      "updated_at": "2026-12-11T00:00:00Z",
      "updated_by": "daily-stat"
    }
  ]
}
```

没有实例的部门也会落一行 `instance_total: 0`。

### 1.2 统计详情

```bash
curl -u admin:admin123 http://127.0.0.1:8000/api/daily-stats/3/
```

### 1.3 手动补跑

```bash
curl -u admin:admin123 -X POST http://127.0.0.1:8000/api/daily-stats/trigger/ \
  -H "Content-Type: application/json" \
  -d '{"stat_date": "2026-12-10"}'
```

`stat_date` 可省略，默认昨天；响应：

```json
{"stat_date": "2026-12-10", "department_rows": 3, "instance_total": 8}
```

## 2. 集群维度统计

`cluster_key=0` 表示「未归类」（实例没有集群），`cluster` 字段为 `null`。

### 2.1 统计列表

```bash
curl -u admin:admin123 "http://127.0.0.1:8000/api/daily-cluster-stats/?page=1"
```

响应：

```json
{
  "count": 2,
  "next": null,
  "previous": null,
  "results": [
    {
      "id": 7,
      "stat_date": "2026-12-10",
      "cluster": 2,
      "cluster_name": "订单主集群",
      "cluster_key": 2,
      "instance_total": 3,
      "instance_ids": [1, 2, 3],
      "created_at": "2026-12-11T00:00:00Z",
      "created_by": "daily-stat",
      "updated_at": "2026-12-11T00:00:00Z",
      "updated_by": "daily-stat"
    },
    {
      "id": 8,
      "stat_date": "2026-12-10",
      "cluster": null,
      "cluster_name": "未归类",
      "cluster_key": 0,
      "instance_total": 1,
      "instance_ids": [4],
      "created_at": "2026-12-11T00:00:00Z",
      "created_by": "daily-stat",
      "updated_at": "2026-12-11T00:00:00Z",
      "updated_by": "daily-stat"
    }
  ]
}
```

### 2.2 统计详情

```bash
curl -u admin:admin123 http://127.0.0.1:8000/api/daily-cluster-stats/7/
```

### 2.3 手动补跑

```bash
curl -u admin:admin123 -X POST http://127.0.0.1:8000/api/daily-cluster-stats/trigger/ \
  -H "Content-Type: application/json" \
  -d '{"stat_date": "2026-12-10"}'
```

响应：

```json
{"stat_date": "2026-12-10", "cluster_rows": 5, "instance_total": 8}
```

---

# 五、需求 5：请求耗时日志

中间件 `ops.request_cost_middleware.APITimingMiddleware` 对每个请求计时，
经内存队列 + Celery 批量写入 `ops_request_cost_log`；接口**只读**。

资源：`/api/request-cost-logs/`。

## 5.1 耗时列表

```bash
curl -u admin:admin123 "http://127.0.0.1:8000/api/request-cost-logs/?search=/api/db-instances/&page=1"
```

响应：

```json
{
  "count": 1,
  "next": null,
  "previous": null,
  "results": [
    {
      "id": 345,
      "request": "4a5c1e0e-2b7d-4c1a-9f0e-8d3b2a1c6f11",
      "method": "POST",
      "path": "/api/db-instances/",
      "route_key": "/api/db-instances/",
      "client_ip": "127.0.0.1",
      "user": 1,
      "status_code": 201,
      "duration_ms": 211,
      "cost_bucket": "100to500",
      "is_slow": false,
      "slow_threshold_ms": 500,
      "sql_count": null,
      "created_at": "2026-12-11T02:00:00Z",
      "created_by": "",
      "updated_at": "2026-12-11T02:00:00Z",
      "updated_by": ""
    }
  ]
}
```

字段说明：`cost_bucket` 固定分桶 `lt10` / `10to100` / `100to500` / `gte500`；
`is_slow = duration_ms >= slow_threshold_ms`（阈值默认 500，可配 `SLOW_REQUEST_THRESHOLD_MS`）。

## 5.2 耗时详情

```bash
curl -u admin:admin123 http://127.0.0.1:8000/api/request-cost-logs/345/
```

## 5.3 验证只读

```bash
curl -u admin:admin123 -X DELETE http://127.0.0.1:8000/api/request-cost-logs/345/
```

返回 `405`。

---

# 六、凭证访问审计

资源：`/api/secret-access-logs/`，只开放 `GET` 列表、`GET` 详情、`POST` 新增；
`PUT` / `PATCH` / `DELETE` 返回 `405`，模型自身也禁止修改/删除。

## 6.1 审计列表

```bash
curl -u admin:admin123 "http://127.0.0.1:8000/api/secret-access-logs/?search=admin&page=1"
```

响应：

```json
{
  "count": 1,
  "next": null,
  "previous": null,
  "results": [
    {
      "id": 9,
      "credential": 1,
      "credential_label": "10.0.0.8:3306/app_user",
      "accessor": "admin",
      "access_type": "rotate",
      "access_type_display": "轮换操作",
      "client_ip": "127.0.0.1",
      "result": "success",
      "result_display": "成功",
      "deny_reason": "",
      "created_at": "2026-12-11T00:00:03Z",
      "created_by": "",
      "updated_at": "2026-12-11T00:00:03Z",
      "updated_by": ""
    }
  ]
}
```

## 6.2 审计详情

```bash
curl -u admin:admin123 http://127.0.0.1:8000/api/secret-access-logs/9/
```

## 6.3 追加审计记录

`access_type`：`api` / `view` / `rotate`；`result`：`success` / `denied` / `error`。
`result=denied` 时必须带 `deny_reason`。

```bash
curl -u admin:admin123 -X POST http://127.0.0.1:8000/api/secret-access-logs/ \
  -H "Content-Type: application/json" \
  -d '{"credential":1,"accessor":"admin","access_type":"view",
       "client_ip":"127.0.0.1","result":"success"}'
```

---

# 七、周期任务（Celery beat）

| 任务 | 触发 | 说明 |
| --- | --- | --- |
| `scheduled_password_rotation` | 每分钟 | 扫描到期凭证，按哈希错峰到 120 分钟窗口 |
| `scheduled_expire_pending_rotations` | 每 10 分钟 | 超时轮换收尾 + 卡死巡检 |
| `scheduled_discard_old_passwords` | 每 10 分钟 | 回收过保留期的旧口令 |
| `scheduled_rotation_coverage_audit` | 每天 08:00 | 巡检没有自动轮换凭证的实例，写 ERROR 日志 |
| `aggregate_daily_instance_stat` | 每天 00:00 | 统计昨天各部门 / 集群实例数量 |
| `probe_all_instances` | 每 5 分钟 | 主动探测全部实例 |

手动巡检轮换覆盖：

```bash
python manage.py audit_rotation_coverage
# 有缺口时非 0 退出，便于 CI / 巡检脚本
python manage.py audit_rotation_coverage --fail-on-issue
```

---

# 八、错误示例汇总

```bash
# 未登录
curl -i http://127.0.0.1:8000/api/departments/
# HTTP/1.1 403 Forbidden

# 外键受限：删除仍有实例的集群（集群是硬删，RESTRICT 生效）
curl -u admin:admin123 -X DELETE http://127.0.0.1:8000/api/clusters/2/
# 400 {"detail": "存在关联记录（on_delete=PROTECT/RESTRICT），请先处理关联数据再删除"}

# 实例重复
curl -u admin:admin123 -X POST http://127.0.0.1:8000/api/db-instances/ \
  -H "Content-Type: application/json" \
  -d '{"department":1,"host":"10.0.0.8","port":3306}'
# 400 {"host": ["该 host:port 已存在"]}

# 只读资源
curl -u admin:admin123 -X DELETE http://127.0.0.1:8000/api/request-cost-logs/1/
# 405
```
