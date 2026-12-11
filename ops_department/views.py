from common.viewsets import SoftDeleteModelViewSet
from ops_department.models import OpsDepartmentModel
from ops_department.serializer import OpsDepartmentModelSerializer


class OpsDepartmentViewSet(SoftDeleteModelViewSet):
    """
        部门 CRUD：/api/departments/
        继承 ProBaseModel，destroy 走软删；
    """

    queryset = OpsDepartmentModel.objects.all().select_related("leader")
    serializer_class = OpsDepartmentModelSerializer
    search_fields = ["dept_code", "name", "leader__username"]
