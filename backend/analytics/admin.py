from django.contrib import admin

from .models import BaselineCount, BaselineDataset, BaselineSourceAggregate, ScenarioRun


@admin.register(BaselineDataset)
class BaselineDatasetAdmin(admin.ModelAdmin):
    list_display = ('dataset_key', 'version', 'scope', 'site', 'jcode', 'status', 'is_current')
    list_filter = ('scope', 'status', 'is_current')
    search_fields = ('dataset_key', 'source_name', 'source_version')


@admin.register(ScenarioRun)
class ScenarioRunAdmin(admin.ModelAdmin):
    list_display = ('id', 'site', 'baseline', 'strategy', 'status', 'calculation_fingerprint', 'created_at')
    list_filter = ('status', 'engine_version')


@admin.register(BaselineCount)
class BaselineCountAdmin(admin.ModelAdmin):
    list_display = ('baseline', 'mode', 'severity', 'age', 'gender', 'count', 'status')
    list_filter = ('severity', 'status', 'mode')


@admin.register(BaselineSourceAggregate)
class BaselineSourceAggregateAdmin(admin.ModelAdmin):
    list_display = ('baseline', 'mode', 'severity', 'age', 'gender', 'count', 'is_independent')
