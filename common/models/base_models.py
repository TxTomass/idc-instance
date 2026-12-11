from django.utils import timezone

from django.db import models


class BaseModel(models.Model):
    """
        公共字段抽象基类：创建时间、创建人名称、修改时间、修改人名称。
        abstract = True 表示不生成独立的数据表，仅把字段继承给子模型。
    """

    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    created_by = models.CharField("创建人名称", max_length=100, blank=True, default="")
    updated_at = models.DateTimeField("修改时间", auto_now=True)
    updated_by = models.CharField("修改人名称", max_length=100, blank=True, default="")

    class Meta:
        abstract = True


class ProBaseModel(BaseModel, models.Model):
    is_deleted = models.BooleanField('是否删除', default=False, db_index=True)
    deleted_at = models.DateTimeField('删除时间', null=True, blank=True)
    deleted_by = models.CharField('删除人', max_length=32, blank=True, default='')

    class Meta:
        abstract = True

    def delete(self, using=None, keep_parents=False, operator=""):
        # 软删除：只打标记并记录删除时间/操作人，数据仍保留在库中
        self.is_deleted = True
        self.deleted_at = timezone.now()
        if operator:
            self.deleted_by = operator[:32]
        self.save(
            update_fields=['is_deleted', 'deleted_at', 'deleted_by', 'updated_at']
        )

    def hard_delete(self, using=None, keep_parents=False):
        # 硬删除
        super().delete(using=using, keep_parents=keep_parents)

