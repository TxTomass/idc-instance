"""项目总路由：所有业务 ViewSet 统一在此注册，/api/ 根路径可浏览全部资源。

鉴权只用 Django 后台账号（/admin/），不再提供自建的用户 / 角色 / 授权 / 删除策略接口。
"""
from django.contrib import admin
from django.urls import include, path
from rest_framework.routers import DefaultRouter

from ops_cluster.views import OpsClusterViewSet
from ops_daily_instance_stat.views import (
    OpsDailyClusterInstancesStatViewSet,
    OpsDailyInstancesStatViewSet,
)
from ops_db_instance.views import OpsDbInstanceViewSet
from ops_department.views import OpsDepartmentViewSet
from ops_instance_credential.views import OpsInstanceCredentialViewSet
from ops_instance_probe_log.views import OpsInstanceProbeLogViewSet
from ops_password_rotate_log.views import OpsPasswordRotateLogViewSet
from ops_request_cost_log.views import OpsRequestCostLogViewSet
from ops_secret_access_log.views import SecretAccessLogViewSet

router = DefaultRouter()

# 资产：部门 / 集群 / 实例 / 凭证
# 部门管理
router.register("departments", OpsDepartmentViewSet, basename="department")
# 集群管理
router.register("clusters", OpsClusterViewSet, basename="cluster")
# 实例管理
router.register("db-instances", OpsDbInstanceViewSet, basename="db-instance")
# 实例密码管理
router.register("credentials", OpsInstanceCredentialViewSet, basename="credential")

# 日志与统计
router.register("password-rotate-logs", OpsPasswordRotateLogViewSet, basename="password-rotate-log")
# tcp探测实例记录
router.register("probe-logs", OpsInstanceProbeLogViewSet, basename="probe-log")
# 日常统计：
#   daily-stats          实例数量统计·部门维度（零点定时），POST .../trigger/ 手动补跑
#   daily-cluster-stats  实例数量统计·集群维度（零点定时），POST .../trigger/ 手动补跑
router.register("daily-stats", OpsDailyInstancesStatViewSet, basename="daily-stat")
router.register("daily-cluster-stats", OpsDailyClusterInstancesStatViewSet, basename="daily-cluster-stat")
router.register("request-cost-logs", OpsRequestCostLogViewSet, basename="request-cost-log")
# 审计表：只开放 list / retrieve / create
router.register("secret-access-logs", SecretAccessLogViewSet, basename="secret-access-log")


urlpatterns = [
    path('admin/', admin.site.urls),
    path('api/', include(router.urls)),
]
