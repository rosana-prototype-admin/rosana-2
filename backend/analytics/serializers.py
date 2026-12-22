from rest_framework import serializers

from .engine import AnalyticsValidationError, _validate_primary, validate_legacy_combined
from .models import BaselineCount, BaselineDataset, BaselineSourceAggregate, ScenarioRun
from .provenance import scenario_reproducibility
from .services import _baseline_primary, validate_baseline


class BaselineCountSerializer(serializers.ModelSerializer):
    class Meta:
        model = BaselineCount
        fields = [
            'id', 'baseline', 'mode', 'severity', 'age', 'gender', 'count',
            'status', 'units', 'provenance',
        ]
        read_only_fields = fields


class BaselineSourceAggregateSerializer(serializers.ModelSerializer):
    class Meta:
        model = BaselineSourceAggregate
        fields = [
            'id', 'baseline', 'mode', 'severity', 'age', 'gender', 'count',
            'units', 'is_independent', 'provenance',
        ]
        read_only_fields = fields


class BaselineDatasetSerializer(serializers.ModelSerializer):
    counts = BaselineCountSerializer(many=True, read_only=True)
    source_aggregates = BaselineSourceAggregateSerializer(many=True, read_only=True)
    validation = serializers.SerializerMethodField()

    class Meta:
        model = BaselineDataset
        fields = [
            'id', 'dataset_key', 'version', 'scope', 'site', 'jcode',
            'reference_start', 'reference_end', 'source_type', 'source_name',
            'source_version', 'estimation_method', 'count_contract', 'primary_counts', 'human_primary',
            'vehicle_primary', 'provenance', 'completeness', 'uncertainty',
            'status', 'is_current', 'created_by', 'created_at', 'modified_at',
            'counts', 'source_aggregates', 'validation',
        ]
        read_only_fields = ['id', 'site', 'jcode', 'created_by', 'created_at', 'modified_at']

    def get_validation(self, instance):
        return validate_baseline(instance)

    def to_representation(self, instance):
        representation = super().to_representation(instance)
        if instance.count_contract == BaselineDataset.Contract.REV1G:
            counts = getattr(instance, 'counts', None)
            if counts is not None and counts.exists():
                human, vehicle = _baseline_primary(instance)
                representation['human_primary'] = human
                representation['vehicle_primary'] = vehicle
        return representation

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
    reproducibility = serializers.SerializerMethodField()

    class Meta:
        model = ScenarioRun
        fields = [
            'id', 'site', 'baseline', 'strategy', 'engine_version', 'inputs',
            'calculation_fingerprint', 'reproducibility', 'outputs', 'warnings',
            'status', 'created_by', 'created_at',
        ]
        read_only_fields = [
            'id', 'site', 'outputs', 'warnings', 'status', 'created_by',
            'created_at', 'engine_version',
            'calculation_fingerprint',
        ]
        extra_kwargs = {'strategy': {'required': True}}

    def get_reproducibility(self, instance):
        return scenario_reproducibility(instance)

    def validate_inputs(self, value):
        if not isinstance(value, dict):
            raise serializers.ValidationError('inputs must be a JSON object.')
        return value
