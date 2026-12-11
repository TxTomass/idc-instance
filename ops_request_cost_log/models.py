from django.db import models
from common.models.base_models import BaseModel


class OpsRequestCostLogModel(BaseModel):
    """请求耗时表"""

    request = models.CharField("请求唯一标识",max_length=36, unique=True)
    method = models.CharField("HTTP方法",max_length=8 )
    path = models.CharField("请求路径",max_length=255 )
    route_key = models.CharField("路由",max_length=255, null=True, blank=True )
    client_ip = models.CharField("客户端地址",max_length=255, null=True, blank=True )
    user = models.BigIntegerField('访问用户', null=True, blank=True)
    status_code = models.PositiveSmallIntegerField("HTTP状态码" )


    duration_ms =  models.IntegerField("请求总耗时(ms)")
    # 耗时分桶，取值lt10、10to100、100to500、gte500
    cost_bucket = models.CharField("耗时拆分", max_length=16)
    is_slow = models.BooleanField("是否慢请求", default=False)
    slow_threshold_ms = models.PositiveSmallIntegerField("慢请求阈值(ms)", default=500)
    sql_count = models.IntegerField("SQL请求次数", null=True, blank=True)


    class Meta:
        db_table = "ops_request_cost_log"
        verbose_name = "请求耗时表"

