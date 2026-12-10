from django.contrib import admin

from .models import BaselineDataset, ScenarioRun


@admin.register(BaselineDataset)
class BaselineDatasetAdmin(admin.ModelAdmin):
    list_display = ('dataset_key', 'version', 'scope', 'site', 'jcode', 'status', 'is_current')
    list_filter = ('scope', 'status', 'is_current')
    search_fields = ('dataset_key', 'source_name', 'source_version')


@admin.register(ScenarioRun)
class ScenarioRunAdmin(admin.ModelAdmin):
    list_display = ('id', 'site', 'baseline', 'strategy', 'status', 'created_at')
    list_filter = ('status', 'engine_version')
