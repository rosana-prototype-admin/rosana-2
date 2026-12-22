"""Calculation snapshots used to make analytics runs reproducible."""

import hashlib
import json

from django.core.serializers.json import DjangoJSONEncoder

from cmfs.models import CMF, CMFCoefficient, CMFMetadata
from projects.models import Strategy

from .models import BaselineCount, BaselineDataset, BaselineSourceAggregate


SNAPSHOT_SCHEMA = 'p0-2'


def _canonical_json(value):
    return json.dumps(value, cls=DjangoJSONEncoder, sort_keys=True, separators=(',', ':'))


def fingerprint_snapshot(snapshot):
    return hashlib.sha256(_canonical_json(snapshot).encode('utf-8')).hexdigest()


def _cmf_snapshot(cmf):
    if cmf is None:
        return None
    metadata = CMFMetadata.objects.filter(cmf_id=cmf.pk).values(
        'cmf_group1', 'cmf_group2', 'cmf_group3', 'descr_en_us', 'descr_en_au',
        'descr_en_ca', 'descr_fr_ca', 'descr_es', 'cmf_math', 'mod_code1',
        'mod_code2', 'mod_code3', 'mod_code4', 'mod_code5', 'age_0004',
        'age_0509', 'age_1014', 'age_1519', 'age_2064', 'age_65up',
        'parameter_metadata', 'applicability_factors', 'evidence_status', 'reference_condition',
        'calibration_domain',
    ).first()
    coefficients = list(
        CMFCoefficient.objects.filter(cmf_id=cmf.pk)
        .order_by('travel_mode', 'severity')
        .values('travel_mode', 'severity', 'coefficient_a', 'coefficient_b', 'coefficient_c')
    )
    return {
        'id': cmf.pk,
        'code': cmf.code,
        'title': cmf.title,
        'is_builtin': cmf.is_builtin,
        'base_cmf_id': cmf.base_cmf_id,
        'permission_scope': cmf.permission_scope,
        'cmf_source': cmf.cmf_source,
        'metadata': metadata or {},
        'coefficients': coefficients,
    }


def _baseline_snapshot(baseline):
    counts = list(
        BaselineCount.objects.filter(baseline_id=baseline.pk)
        .order_by('mode', 'severity', 'age', 'gender')
        .values('mode', 'severity', 'age', 'gender', 'count', 'status', 'units', 'provenance')
    )
    aggregates = list(
        BaselineSourceAggregate.objects.filter(baseline_id=baseline.pk)
        .order_by('mode', 'severity', 'age', 'gender')
        .values('mode', 'severity', 'age', 'gender', 'count', 'units', 'is_independent', 'provenance')
    )
    return {
        'id': baseline.pk,
        'dataset_key': baseline.dataset_key,
        'version': baseline.version,
        'scope': baseline.scope,
        'reference_start': baseline.reference_start.isoformat() if baseline.reference_start else None,
        'reference_end': baseline.reference_end.isoformat() if baseline.reference_end else None,
        'source_type': baseline.source_type,
        'source_name': baseline.source_name,
        'source_version': baseline.source_version,
        'estimation_method': baseline.estimation_method,
        'count_contract': baseline.count_contract,
        'primary_counts': baseline.primary_counts,
        'human_primary': baseline.human_primary,
        'vehicle_primary': baseline.vehicle_primary,
        'provenance': baseline.provenance,
        'completeness': baseline.completeness,
        'uncertainty': baseline.uncertainty,
        'status': baseline.status,
        'is_current': baseline.is_current,
        'counts': counts,
        'source_aggregates': aggregates,
    }


def _strategy_snapshot(strategy):
    if strategy is None:
        return None
    current = (
        Strategy.objects.select_related('intervention_type__cmf')
        .get(pk=strategy.pk)
    )
    intervention_type = current.intervention_type
    return {
        'id': current.pk,
        'selected': current.selected,
        'details': current.details,
        'intervention_type': {
            'id': intervention_type.pk,
            'name': intervention_type.name,
            'category': intervention_type.category,
            'description': intervention_type.description,
            'is_active': intervention_type.is_active,
            'cmf': _cmf_snapshot(intervention_type.cmf),
        },
    }


def build_scenario_snapshot(baseline, strategy, inputs):
    """Capture every persisted value that can affect a P0 scenario result."""
    selected_ids = inputs.get('selected_cmf_ids', [])
    if not isinstance(selected_ids, list):
        selected_ids = []
    selected_ids = [value for value in selected_ids if isinstance(value, int) and not isinstance(value, bool)]
    selected_cmfs = list(
        CMF.objects.filter(pk__in=selected_ids).order_by('pk')
    )
    found_ids = {cmf.pk for cmf in selected_cmfs}
    return {
        'schema': SNAPSHOT_SCHEMA,
        'inputs': inputs,
        'baseline': _baseline_snapshot(baseline),
        'strategy': _strategy_snapshot(strategy),
        'selected_cmfs': [_cmf_snapshot(cmf) for cmf in selected_cmfs],
        'missing_selected_cmf_ids': sorted(set(selected_ids) - found_ids),
    }


def scenario_reproducibility(run):
    """Compare a stored run snapshot with the current persisted source state."""
    stored = run.calculation_snapshot or {}
    stored_fingerprint = run.calculation_fingerprint
    if not stored_fingerprint or not stored:
        return {
            'status': 'not_tracked',
            'is_current': None,
            'changed_components': [],
            'stored_fingerprint': stored_fingerprint,
            'current_fingerprint': None,
        }

    current = build_scenario_snapshot(run.baseline, run.strategy, run.inputs)
    changed_components = []
    for component in ('baseline', 'strategy', 'selected_cmfs', 'missing_selected_cmf_ids', 'inputs'):
        if stored.get(component) != current.get(component):
            changed_components.append(component)
    current_fingerprint = fingerprint_snapshot(current)
    return {
        'status': 'current' if not changed_components else 'stale',
        'is_current': not changed_components and current_fingerprint == stored_fingerprint,
        'changed_components': changed_components,
        'stored_fingerprint': stored_fingerprint,
        'current_fingerprint': current_fingerprint,
    }
