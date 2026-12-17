from rest_framework import serializers

from .engine import AnalyticsValidationError, _validate_primary, validate_legacy_combined
from .models import BaselineDataset, ScenarioRun


class BaselineDatasetSerializer(serializers.ModelSerializer):
    class Meta:
        model = BaselineDataset
        fields = [
            'id', 'dataset_key', 'version', 'scope', 'site', 'jcode',
            'reference_start', 'reference_end', 'source_type', 'source_name',
            'source_version', 'estimation_method', 'count_contract', 'primary_counts', 'human_primary',
            'vehicle_primary', 'provenance', 'completeness', 'uncertainty',
            'status', 'is_current', 'created_by', 'created_at', 'modified_at',
        ]
        read_only_fields = ['id', 'site', 'jcode', 'created_by', 'created_at', 'modified_at']

    def validate(self, attrs):
        primary = attrs.get('primary_counts', getattr(self.instance, 'primary_counts', None))
        human = attrs.get('human_primary', getattr(self.instance, 'human_primary', None))
        vehicle = attrs.get('vehicle_primary', getattr(self.instance, 'vehicle_primary', None))
        try:
            if primary:
                try:
                    validate_legacy_combined(primary)
                except AnalyticsValidationError:
                    _validate_primary(primary)
            else:
                _validate_primary(human, vehicle)
        except AnalyticsValidationError as exc:
            raise serializers.ValidationError({'primary_counts': str(exc)}) from exc
        return attrs


class ScenarioRunSerializer(serializers.ModelSerializer):
    class Meta:
        model = ScenarioRun
        fields = [
            'id', 'site', 'baseline', 'strategy', 'engine_version', 'inputs',
            'outputs', 'warnings', 'status', 'created_by', 'created_at',
        ]
        read_only_fields = [
            'id', 'site', 'outputs', 'warnings', 'status', 'created_by',
            'created_at', 'engine_version',
        ]
        extra_kwargs = {'strategy': {'required': True}}

    def validate_inputs(self, value):
        if not isinstance(value, dict):
            raise serializers.ValidationError('inputs must be a JSON object.')
        return value
