"""Server-side Rev1G baseline and scenario calculation services."""

from .engine import (
    AnalyticsValidationError,
    HUMAN_PRIMARY_SHAPE,
    VEHICLE_PRIMARY_SHAPE,
    _coerce_primary,
    _factor_at,
    _is_number,
    add_arrays,
    cellwise,
    cohort,
    conserve_n,
    evaluate_cmf,
    effective_cmf,
    pack,
)
from .models import BaselineCount, BaselineDataset
from .provenance import scenario_reproducibility
from cmfs.parameter_metadata import get_parameter_metadata
from cmfs.applicability import catalog_applicability
from cmfs.validation import validate_cmf


REQUIRED_SEVERITIES = ('K', 'A', 'B', 'C')
OPTIONAL_HUMAN_SEVERITIES = ('U', 'N')
HUMAN_SEVERITIES = REQUIRED_SEVERITIES + OPTIONAL_HUMAN_SEVERITIES
CATALOG_SEVERITIES = HUMAN_SEVERITIES + ('V',)
SCENARIO_CONTROL_INPUTS = {
    'use_catalog_cmf', 'severity_only', 'conserve_n', 'cmf0', 'cmf1', 'vehicle_ecmf',
    'project_cost', 'installation_cost', 'maintenance_cost', 'service_life', 'selected_cmf_ids',
    'use_catalog_applicability',
}


def validate_strategy_inputs(strategy, inputs):
    """Validate declared Strategy parameters before the calculation engine runs."""
    if strategy is None or not inputs.get('use_catalog_cmf', True):
        return
    cmf = getattr(getattr(strategy, 'intervention_type', None), 'cmf', None)
    if cmf is None:
        raise AnalyticsValidationError('The selected Strategy has no catalog CMF.')
    if getattr(cmf, 'pk', None):
        validation = validate_cmf(cmf)
        if not validation['ready_for_analysis']:
            issue = validation['issues'][0] if validation['issues'] else 'CMF validation failed.'
            raise AnalyticsValidationError(f'The selected catalog CMF is invalid: {issue}')
    if inputs.get('use_catalog_applicability') and catalog_applicability(cmf) is None:
        raise AnalyticsValidationError('The selected catalog CMF has no applicability factor matrix.')
    declared = get_parameter_metadata(cmf)
    declared_by_key = {item['key']: item for item in declared}
    for item in declared:
        key = item['key']
        if item.get('required') and key not in inputs:
            raise AnalyticsValidationError(f'Missing required Strategy input: {key}.')
        if key not in inputs or inputs[key] in (None, ''):
            continue
        value = inputs[key]
        if isinstance(value, bool) or not _is_number(value):
            raise AnalyticsValidationError(f'Strategy input {key} must be numeric.')
        minimum = item.get('minimum')
        maximum = item.get('maximum')
        if (minimum is not None and value < minimum) or (maximum is not None and value > maximum):
            raise AnalyticsValidationError(f'Strategy input {key} is outside its declared bounds.')
    undeclared_parameters = {
        key for key in inputs
        if key not in declared_by_key and key not in SCENARIO_CONTROL_INPUTS
    }
    if undeclared_parameters:
        keys = ', '.join(sorted(undeclared_parameters))
        raise AnalyticsValidationError(f'Undeclared Strategy inputs: {keys}.')


def _add(left, right):
    if left is None or right is None:
        return None
    return left + right


def _add_vehicle(left, right):
    return [_add(left[index], right[index]) for index in range(5)]


def _map_factor(value, operation):
    if _is_number(value) or value is None:
        return None if value is None else operation(value)
    if not isinstance(value, list):
        raise AnalyticsValidationError('A factor must be a number or a supported list shape.')
    return [_map_factor(item, operation) for item in value]


def _unavailable_categories(human, vehicle):
    unavailable = []
    for index, label in enumerate(('K', 'A', 'B', 'C', 'U', 'N')):
        if any(
            human[mode][index][cohort_index] is None
            for mode in range(5)
            for cohort_index in range(35)
        ):
            unavailable.append(label)
    if any(value is None for value in vehicle):
        unavailable.append('V')
    return unavailable


def _validate_factor(value, label, minimum=0, maximum=None, vehicle=False):
    cells = [(mode, 0, 0) for mode in range(5)] if vehicle else [
        (mode, severity, cohort_index)
        for mode in range(5) for severity in range(6) for cohort_index in range(35)
    ]
    for mode, severity, cohort_index in cells:
        factor = _factor_at(value, mode, severity, cohort_index, vehicle=vehicle)
        if factor is None:
            continue
        if factor < minimum or (maximum is not None and factor > maximum):
            upper = f' and at most {maximum}' if maximum is not None else ''
            raise AnalyticsValidationError(f'{label} must be at least {minimum}{upper}.')


def _from_count_rows(baseline):
    """Build independent cells from additive BaselineCount rows, if present."""
    manager = getattr(baseline, 'counts', None)
    if manager is None or not manager.exists():
        return None
    human = [[[None for _ in range(35)] for _ in range(6)] for _ in range(5)]
    vehicle = [None for _ in range(5)]
    for row in manager.all():
        value = row.count if row.status != 'unavailable' else None
        if row.severity == 'V':
            if row.age != 0 or row.gender != 0:
                raise AnalyticsValidationError('Vehicle baseline rows must use age=0 and gender=0.')
            vehicle[row.mode - 1] = value
        else:
            if not (1 <= row.age <= 7 and 1 <= row.gender <= 5):
                raise AnalyticsValidationError('Human baseline rows must use valid age and gender cohorts.')
            human[row.mode - 1][('K', 'A', 'B', 'C', 'U', 'N').index(row.severity)][cohort(row.age, row.gender) - 1] = value
    return human, vehicle


def _baseline_primary(baseline):
    rows = _from_count_rows(baseline)
    if rows is not None:
        return rows

    human = getattr(baseline, 'human_primary_rev1g', None)
    vehicle = getattr(baseline, 'vehicle_primary_rev1g', None)
    if human and vehicle:
        return _coerce_primary(human, vehicle)

    human = getattr(baseline, 'human_primary', None)
    vehicle = getattr(baseline, 'vehicle_primary', None)
    if human and vehicle:
        # The explicit split fields have an unambiguous legacy conversion.
        return _coerce_primary(human, vehicle)
    raise AnalyticsValidationError(
        'Baseline has no Rev1G BaselineCount rows or explicit human/vehicle primary cells.'
    )


def validate_baseline(baseline):
    """Return an API-safe completeness and consistency report for a baseline."""
    contract = getattr(baseline, 'count_contract', BaselineDataset.Contract.LEGACY)
    manager = getattr(baseline, 'counts', None)
    aggregate_manager = getattr(baseline, 'source_aggregates', None)
    if contract != BaselineDataset.Contract.REV1G or manager is None:
        return {
            'contract': contract,
            'status': 'legacy',
            'counts': {
                'total': 0,
                'human': 0,
                'vehicle': 0,
                'observed': 0,
                'estimated': 0,
                'unavailable': 0,
            },
            'required_cells': {'total': 0, 'available': 0, 'missing': 0},
            'missing_required': [],
            'unavailable_by_severity': {},
            'n_v': {
                'N': {'status': 'not_provided', 'total': 0, 'available': 0, 'known_zero': 0, 'unavailable': 0},
                'V': {'status': 'not_provided', 'total': 0, 'available': 0, 'known_zero': 0, 'unavailable': 0},
            },
            'source_aggregates': {'total': 0, 'expected': 0, 'missing': 0},
            'issues': ['This baseline uses the legacy JSON count contract.'],
        }

    rows = list(manager.all())
    human_rows = [row for row in rows if row.severity != BaselineCount.Severity.V]
    vehicle_rows = [row for row in rows if row.severity == BaselineCount.Severity.V]
    counts = {
        'total': len(rows),
        'human': len(human_rows),
        'vehicle': len(vehicle_rows),
        'observed': sum(row.status == BaselineCount.Status.OBSERVED for row in rows),
        'estimated': sum(row.status == BaselineCount.Status.ESTIMATED for row in rows),
        'unavailable': sum(
            row.status == BaselineCount.Status.UNAVAILABLE or row.count is None for row in rows
        ),
    }
    missing_required = []
    unavailable_by_severity = {severity: 0 for severity in ('U', 'N', 'V')}
    row_map = {(row.mode, row.severity, row.age, row.gender): row for row in rows}

    def cell_state(row):
        if row is None or row.status == BaselineCount.Status.UNAVAILABLE or row.count is None:
            return 'unavailable'
        if row.count == 0:
            return 'known_zero'
        return 'available'

    def allocation_report(severity, expected_cells, cells):
        states = [cell_state(row) for row in cells]
        available = sum(state != 'unavailable' for state in states)
        known_zero = sum(state == 'known_zero' for state in states)
        unavailable = states.count('unavailable')
        if available == 0:
            status = 'unavailable'
        elif available < expected_cells:
            status = 'partial'
        else:
            status = 'complete'
        return {
            'status': status,
            'total': expected_cells,
            'available': available,
            'known_zero': known_zero,
            'unavailable': unavailable,
        }

    n_cells = [
        row_map.get((mode, BaselineCount.Severity.N, age, gender))
        for mode in range(1, 6)
        for age in range(1, 8)
        for gender in range(1, 6)
    ]
    v_cells = [row_map.get((mode, BaselineCount.Severity.V, 0, 0)) for mode in range(1, 6)]
    n_v = {
        'N': allocation_report(BaselineCount.Severity.N, 5 * 7 * 5, n_cells),
        'V': allocation_report(BaselineCount.Severity.V, 5, v_cells),
    }
    source_v = {}
    if aggregate_manager is not None:
        source_v = {
            row.mode: row for row in aggregate_manager.filter(severity=BaselineCount.Severity.V)
        }
    v_source_total = sum(
        row.count for row in source_v.values() if row.count is not None
    ) if source_v else None
    v_allocated_total = sum(row.count for row in v_cells if cell_state(row) != 'unavailable')
    n_v['V'].update({
        'source_total': v_source_total,
        'allocated_total': v_allocated_total,
        'allocation_difference': (
            v_allocated_total - v_source_total
            if v_source_total is not None and n_v['V']['status'] == 'complete'
            else None
        ),
    })
    if v_source_total is not None and n_v['V']['status'] != 'complete':
        n_v['V']['status'] = 'source_total_only' if n_v['V']['available'] == 0 else 'partial'

    for mode in range(1, 6):
        for severity in HUMAN_SEVERITIES:
            for age in range(1, 8):
                for gender in range(1, 6):
                    row = row_map.get((mode, severity, age, gender))
                    unavailable = row is None or row.status == BaselineCount.Status.UNAVAILABLE or row.count is None
                    if unavailable and severity in REQUIRED_SEVERITIES:
                        missing_required.append({
                            'mode': mode,
                            'severity': severity,
                            'age': age,
                            'gender': gender,
                        })
                    if unavailable and severity in unavailable_by_severity:
                        unavailable_by_severity[severity] += 1
        row = row_map.get((mode, BaselineCount.Severity.V, 0, 0))
        if row is None or row.status == BaselineCount.Status.UNAVAILABLE or row.count is None:
            unavailable_by_severity['V'] += 1

    required_total = len(REQUIRED_SEVERITIES) * 5 * 7 * 5
    required_missing = len(missing_required)
    aggregate_total = aggregate_manager.count() if aggregate_manager is not None else 0
    aggregate_expected = 5 * 7
    issues = []
    if missing_required:
        issues.append('Required K/A/B/C human cells are missing or unavailable.')
    if aggregate_total < aggregate_expected:
        issues.append('Source aggregate totals are incomplete.')
    n_v_warnings = []
    if n_v['V']['status'] == 'source_total_only':
        n_v_warnings.append('Damaged-vehicle totals are available only at mode level; age/gender allocation is unavailable.')
    elif n_v['V']['status'] == 'partial':
        n_v_warnings.append('Damaged-vehicle allocation is incomplete.')
    if n_v['N']['status'] in {'unavailable', 'partial'}:
        n_v_warnings.append('No-injury N cells are incomplete; results will be labeled as partial for N.')
    status = 'valid' if not issues else 'incomplete'
    return {
        'contract': contract,
        'status': status,
        'counts': counts,
        'required_cells': {
            'total': required_total,
            'available': required_total - required_missing,
            'missing': required_missing,
        },
        'missing_required': missing_required,
        'unavailable_by_severity': unavailable_by_severity,
        'n_v': n_v,
        'n_v_warnings': n_v_warnings,
        'source_aggregates': {
            'total': aggregate_total,
            'expected': aggregate_expected,
            'missing': max(aggregate_expected - aggregate_total, 0),
        },
        'issues': issues,
    }


def _primary_output(human, vehicle, allow_negative=False):
    return {
        'human': human,
        'vehicle': vehicle,
        'runtime': pack(human, vehicle, allow_negative=allow_negative),
    }


def _catalog_cmf(strategy):
    intervention_type = getattr(strategy, 'intervention_type', None)
    cmf = getattr(intervention_type, 'cmf', None)
    if cmf is None:
        raise AnalyticsValidationError('The selected Strategy has no catalog CMF.')

    coefficients = getattr(cmf, 'coefficients', None)
    if coefficients is None:
        raise AnalyticsValidationError('The selected catalog CMF has no coefficients.')
    coefficient_rows = coefficients.all()
    coefficient_map = {
        (row.travel_mode, row.severity): [
            row.coefficient_a,
            row.coefficient_b,
            row.coefficient_c,
        ]
        for row in coefficient_rows
    }
    missing = [
        f'{mode}/{severity}'
        for mode in range(1, 6)
        for severity in CATALOG_SEVERITIES
        if (mode, severity) not in coefficient_map
    ]
    if missing:
        raise AnalyticsValidationError(
            f'The selected catalog CMF is missing coefficient cells: {", ".join(missing)}.'
        )

    metadata = getattr(cmf, 'metadata', None)
    math_form = getattr(metadata, 'cmf_math', 'Q')
    return cmf, coefficient_map, math_form


def _catalog_value(coefficients, math_form, predictor):
    """Evaluate catalog coefficients, including the app's legacy table form."""
    a, b, c = (float(value) for value in coefficients)
    # Existing custom/table CMFs use B as the stored table value with A=C=0.
    # Treating that representation as a constant preserves the established
    # catalog behavior while standard Q constants continue to use C.
    if str(math_form).upper() == 'Q' and a == 0 and c == 0 and b != 0:
        return b
    return evaluate_cmf(coefficients, math_form, predictor)


def _catalog_factors(strategy, inputs, ir0, ir1):
    cmf, coefficient_map, math_form = _catalog_cmf(strategy)
    ti0 = inputs.get('ti0')
    ti1 = inputs.get('ti1')
    human_ecmf = [[None for _ in range(6)] for _ in range(5)]
    human_f0 = [[None for _ in range(6)] for _ in range(5)]
    human_f1 = [[None for _ in range(6)] for _ in range(5)]
    for mode in range(5):
        for severity_index, severity in enumerate(HUMAN_SEVERITIES):
            coefficients = coefficient_map[(mode + 1, severity)]
            cmf0 = _catalog_value(coefficients, math_form, ti0) if ir0 > 0 else 1
            cmf1 = _catalog_value(coefficients, math_form, ti1) if ir1 > 0 else 1
            factor0 = 1 if ir0 == 0 else 1 + ir0 * (cmf0 - 1)
            factor1 = 1 if ir1 == 0 else 1 + ir1 * (cmf1 - 1)
            if factor0 <= 0 or not _is_number(factor1) or factor1 < 0:
                raise AnalyticsValidationError('Catalog CMF produced an invalid implementation-rate factor.')
            human_f0[mode][severity_index] = factor0
            human_f1[mode][severity_index] = factor1
            human_ecmf[mode][severity_index] = factor1 / factor0

    vehicle_ecmf = []
    vehicle_f0 = []
    vehicle_f1 = []
    for mode in range(5):
        coefficients = coefficient_map[(mode + 1, 'V')]
        cmf0 = _catalog_value(coefficients, math_form, ti0) if ir0 > 0 else 1
        cmf1 = _catalog_value(coefficients, math_form, ti1) if ir1 > 0 else 1
        factor0 = 1 if ir0 == 0 else 1 + ir0 * (cmf0 - 1)
        factor1 = 1 if ir1 == 0 else 1 + ir1 * (cmf1 - 1)
        if factor0 <= 0 or not _is_number(factor1) or factor1 < 0:
            raise AnalyticsValidationError('Catalog vehicle CMF produced an invalid implementation-rate factor.')
        vehicle_f0.append(factor0)
        vehicle_f1.append(factor1)
        vehicle_ecmf.append(factor1 / factor0)

    return {
        'cmf': cmf,
        'human_ecmf': human_ecmf,
        'human_f0': human_f0,
        'human_f1': human_f1,
        'vehicle_ecmf': vehicle_ecmf,
        'vehicle_f0': vehicle_f0,
        'vehicle_f1': vehicle_f1,
    }


def evaluate_p0(baseline, inputs, strategy=None):
    """Evaluate one Rev1G scenario using a Strategy catalog CMF when selected."""
    human_bcc, vehicle_bcc = _baseline_primary(baseline)
    ir0 = inputs.get('ir0', 0)
    ir1 = inputs.get('ir1', 1)
    if not _is_number(ir0) or not _is_number(ir1) or not 0 <= ir0 <= 1 or not 0 <= ir1 <= 1:
        raise AnalyticsValidationError('Implementation rates must be between 0 and 1.')
    use_catalog_cmf = strategy is not None and inputs.get('use_catalog_cmf', True)
    if use_catalog_cmf:
        catalog = _catalog_factors(strategy, inputs, ir0, ir1)
        ecmf = catalog['human_ecmf']
        f0 = catalog['human_f0']
        f1 = catalog['human_f1']
        vehicle_ecmf = catalog['vehicle_ecmf']
        vehicle_f0 = catalog['vehicle_f0']
        vehicle_f1 = catalog['vehicle_f1']
        cmf = catalog['cmf']
    else:
        cmf0 = inputs.get('cmf0', 1)
        cmf1 = inputs.get('cmf1', 1)
        ecmf = effective_cmf(ir0, ir1, cmf0, cmf1)
        f0 = 1 if ir0 == 0 else 1 + ir0 * (cmf0 - 1)
        f1 = 1 if ir1 == 0 else 1 + ir1 * (cmf1 - 1)
        vehicle_ecmf = inputs.get('vehicle_ecmf', ecmf)
        if not _is_number(vehicle_ecmf) or vehicle_ecmf < 0:
            raise AnalyticsValidationError('Vehicle ECMF must be a non-negative number.')
        vehicle_f0 = f0
        vehicle_f1 = f1
        cmf = None

    use_catalog_applicability = bool(
        inputs.get('use_catalog_applicability', False) and use_catalog_cmf
    )
    if use_catalog_applicability:
        catalog_factors = catalog_applicability(strategy.intervention_type.cmf)
        if catalog_factors is None:
            raise AnalyticsValidationError('The selected catalog CMF has no applicability factor matrix.')
        human_af, vehicle_af = catalog_factors
    else:
        human_af = inputs.get('human_af', 1)
        vehicle_af = inputs.get('vehicle_af', 1)
    _validate_factor(human_af, 'Human AF', minimum=0, maximum=1)
    _validate_factor(vehicle_af, 'Vehicle AF', minimum=0, maximum=1, vehicle=True)

    human_acc = cellwise(human_bcc, human_af, 1)
    vehicle_acc = cellwise(vehicle_bcc, vehicle_af, 1)
    human_ccc = cellwise(human_acc, 1, _map_factor(ecmf, lambda value: value - 1))
    vehicle_ccc = cellwise(vehicle_acc, 1, _map_factor(vehicle_ecmf, lambda value: value - 1))

    if inputs.get('severity_only', False) and inputs.get('conserve_n', True):
        human_ccc = conserve_n(human_ccc)
        vehicle_ccc = [0 for _ in range(5)]

    human_pcc = add_arrays(human_bcc, human_ccc)
    vehicle_pcc = _add_vehicle(vehicle_bcc, vehicle_ccc)
    unavailable = _unavailable_categories(human_bcc, vehicle_bcc)
    baseline_quality = validate_baseline(baseline)
    warnings = [
        f'{category} baseline counts are unavailable; affected output cells remain unavailable.'
        for category in unavailable
    ]
    warnings.extend(baseline_quality.get('n_v_warnings', []))

    bcc = _primary_output(human_bcc, vehicle_bcc)
    acc = _primary_output(human_acc, vehicle_acc)
    ccc = _primary_output(human_ccc, vehicle_ccc, allow_negative=True)
    pcc = _primary_output(human_pcc, vehicle_pcc)
    economic = calculate_economic_summary(inputs, bcc['runtime'], pcc['runtime'])
    return {
        'bcc': bcc['runtime'],
        'acc': acc['runtime'],
        'ccc': ccc['runtime'],
        'pcc': pcc['runtime'],
        'bcc_human_primary': bcc['human'],
        'bcc_vehicle_primary': bcc['vehicle'],
        'acc_human_primary': acc['human'],
        'acc_vehicle_primary': acc['vehicle'],
        'ccc_human_primary': ccc['human'],
        'ccc_vehicle_primary': ccc['vehicle'],
        'pcc_human_primary': pcc['human'],
        'pcc_vehicle_primary': pcc['vehicle'],
        'effective_cmf': ecmf,
        'f0': f0,
        'f1': f1,
        'vehicle_effective_cmf': vehicle_ecmf,
        'vehicle_f0': vehicle_f0,
        'vehicle_f1': vehicle_f1,
        'applicability_source': 'catalog' if use_catalog_applicability else 'supplied',
        'cmf_source': 'catalog' if use_catalog_cmf else 'explicit',
        'cmf_code': getattr(cmf, 'code', None),
        'cmf_title': getattr(cmf, 'title', None),
        'unavailable_categories': unavailable,
        'baseline_n_v': baseline_quality.get('n_v', {}),
        'economic': economic,
        'warnings': warnings,
    }


def _runtime_severity_total(runtime, severity_index):
    """Aggregate one runtime severity while preserving unavailable cells."""
    values = []
    for mode in range(1, 6):
        cohort_start = 0 if severity_index == 7 else 1
        cohort_end = 1 if severity_index == 7 else 36
        values.extend(runtime[mode][severity_index][cohort_start:cohort_end])
    if any(value is None for value in values):
        return None
    return sum(values)


def calculate_economic_summary(inputs, baseline_runtime, proposed_runtime):
    """Return transparent lifecycle costs without assuming benefit valuations."""
    cost_fields = ('project_cost', 'installation_cost', 'maintenance_cost', 'service_life')
    values = {}
    for field in cost_fields:
        value = inputs.get(field, 0)
        if not _is_number(value) or value < 0:
            raise AnalyticsValidationError(f'{field} must be a non-negative number.')
        values[field] = float(value)

    avoided = {}
    human_levels = ('K', 'A', 'B', 'C', 'U', 'N')
    for index, level in enumerate(human_levels, start=1):
        baseline_total = _runtime_severity_total(baseline_runtime, index)
        proposed_total = _runtime_severity_total(proposed_runtime, index)
        avoided[level] = (
            baseline_total - proposed_total
            if baseline_total is not None and proposed_total is not None
            else None
        )
    vehicle_baseline = _runtime_severity_total(baseline_runtime, 7)
    vehicle_proposed = _runtime_severity_total(proposed_runtime, 7)
    avoided['V'] = (
        vehicle_baseline - vehicle_proposed
        if vehicle_baseline is not None and vehicle_proposed is not None
        else None
    )
    human_avoided = (
        sum(avoided[level] for level in human_levels)
        if all(avoided[level] is not None for level in human_levels)
        else None
    )
    lifecycle_cost = (
        values['project_cost'] + values['installation_cost']
        + values['maintenance_cost'] * values['service_life']
    )
    return {
        'status': 'complete' if human_avoided is not None and avoided['V'] is not None else 'partial',
        'currency': inputs.get('currency', 'USD'),
        'cost_basis': 'nominal',
        'project_cost': values['project_cost'],
        'installation_cost': values['installation_cost'],
        'maintenance_cost_annual': values['maintenance_cost'],
        'service_life_years': values['service_life'],
        'lifecycle_cost': lifecycle_cost,
        'avoided': avoided,
        'avoided_human_total': human_avoided,
        'avoided_vehicle_total': avoided['V'],
        'cost_per_avoided_human': (
            lifecycle_cost / human_avoided if human_avoided and human_avoided > 0 else None
        ),
        'benefit_valuation': 'not_supplied',
        'discounting': 'not_applied',
    }


def _scenario_outcome_summary(outputs):
    levels = ('K', 'A', 'B', 'C', 'U', 'N', 'V')
    baseline_runtime = outputs.get('bcc') or []
    proposed_runtime = outputs.get('pcc') or []
    summary = {}
    for index, level in enumerate(levels, start=1):
        baseline_total = _runtime_severity_total(baseline_runtime, index)
        proposed_total = _runtime_severity_total(proposed_runtime, index)
        summary[level] = {
            'baseline': baseline_total,
            'proposed': proposed_total,
            'avoided': (
                baseline_total - proposed_total
                if baseline_total is not None and proposed_total is not None
                else None
            ),
        }
    return summary


def sensitivity_analysis(run, parameters):
    """Evaluate explicit one-at-a-time parameter values without saving runs."""
    if not isinstance(parameters, dict) or not parameters:
        raise AnalyticsValidationError('parameters must be a non-empty object.')
    if len(parameters) > 10:
        raise AnalyticsValidationError('A sensitivity request may contain at most 10 parameters.')
    base_inputs = dict(run.inputs or {})
    allowed = {
        'ir0', 'ir1', 'human_af', 'vehicle_af', 'ti0', 'ti1', 'cmf0', 'cmf1',
        'vehicle_ecmf', 'project_cost', 'installation_cost', 'maintenance_cost',
        'service_life',
    }
    if run.strategy is not None and base_inputs.get('use_catalog_cmf', True):
        allowed.update(item['key'] for item in get_parameter_metadata(run.strategy.intervention_type.cmf))
    cases = []
    for parameter, values in parameters.items():
        if parameter not in allowed:
            raise AnalyticsValidationError(f'Sensitivity parameter is not supported: {parameter}.')
        if not isinstance(values, list) or not values or len(values) > 20:
            raise AnalyticsValidationError(f'Sensitivity values for {parameter} must be a list of 1 to 20 numbers.')
        for value in values:
            if isinstance(value, bool) or not _is_number(value):
                raise AnalyticsValidationError(f'Sensitivity value for {parameter} must be numeric.')
            inputs = dict(base_inputs)
            inputs[parameter] = value
            validate_strategy_inputs(run.strategy, inputs)
            outputs = evaluate_p0(run.baseline, inputs, strategy=run.strategy)
            cases.append({
                'parameter': parameter,
                'value': value,
                'outcomes': _scenario_outcome_summary(outputs),
                'economic': outputs.get('economic'),
                'warnings': outputs.get('warnings', []),
            })
    return {
        'scenario_id': run.pk,
        'baseline_id': run.baseline_id,
        'source_calculation_fingerprint': run.calculation_fingerprint,
        'reproducibility': scenario_reproducibility(run),
        'method': 'one_at_a_time',
        'cases': cases,
    }


def uncertainty_interval_analysis(run, parameters):
    """Evaluate explicit low/high parameter bounds without probability claims."""
    if not isinstance(parameters, dict) or not parameters:
        raise AnalyticsValidationError('parameters must be a non-empty object.')
    if len(parameters) > 10:
        raise AnalyticsValidationError('An uncertainty request may contain at most 10 parameters.')
    cases = []
    for parameter, bounds in parameters.items():
        if not isinstance(bounds, dict) or set(bounds) != {'low', 'high'}:
            raise AnalyticsValidationError(
                f'Uncertainty bounds for {parameter} must contain only numeric low and high values.'
            )
        low = bounds['low']
        high = bounds['high']
        if isinstance(low, bool) or isinstance(high, bool) or not _is_number(low) or not _is_number(high):
            raise AnalyticsValidationError(f'Uncertainty bounds for {parameter} must be numeric.')
        if low > high:
            raise AnalyticsValidationError(f'Uncertainty low bound cannot exceed high bound for {parameter}.')
        sensitivity = sensitivity_analysis(run, {parameter: [low, high]})
        endpoint_cases = sensitivity['cases']
        low_case, high_case = endpoint_cases

        def value_interval(values):
            if any(value is None for value in values):
                return {'low': None, 'high': None}
            return {'low': min(values), 'high': max(values)}

        outcome_intervals = {
            level: {
                metric: value_interval([case['outcomes'][level][metric] for case in endpoint_cases])
                for metric in ('baseline', 'proposed', 'avoided')
            }
            for level in ('K', 'A', 'B', 'C', 'U', 'N', 'V')
        }
        economic_intervals = {
            metric: value_interval([case['economic'][metric] for case in endpoint_cases])
            for metric in ('lifecycle_cost', 'avoided_human_total', 'avoided_vehicle_total', 'cost_per_avoided_human')
        }
        cases.append({
            'parameter': parameter,
            'bounds': {'low': low, 'high': high},
            'outcomes': outcome_intervals,
            'economic': economic_intervals,
            'warnings': sorted(set(low_case['warnings'] + high_case['warnings'])),
        })
    return {
        'scenario_id': run.pk,
        'baseline_id': run.baseline_id,
        'source_calculation_fingerprint': run.calculation_fingerprint,
        'reproducibility': scenario_reproducibility(run),
        'method': 'endpoint_interval',
        'probability_model': 'not_supplied',
        'cases': cases,
    }


def compare_scenario_runs(runs):
    """Build comparable severity totals for completed runs on one baseline."""
    runs = list(runs)
    if not runs:
        raise ValueError('At least one scenario run is required.')
    baseline_ids = {run.baseline_id for run in runs}
    if len(baseline_ids) != 1:
        raise ValueError('Scenario runs must use the same baseline to be compared.')
    if any(run.status != 'completed' for run in runs):
        raise ValueError('Only completed scenario runs can be compared.')

    levels = ('K', 'A', 'B', 'C', 'U', 'N', 'V')
    comparisons = []
    for run in runs:
        outputs = run.outputs or {}
        baseline_runtime = outputs.get('bcc')
        proposed_runtime = outputs.get('pcc')
        if not baseline_runtime or not proposed_runtime:
            raise ValueError(f'Scenario run {run.pk} has no comparable BCC/PCC outputs.')
        totals = {}
        for index, level in enumerate(levels, start=1):
            baseline_total = _runtime_severity_total(baseline_runtime, index)
            proposed_total = _runtime_severity_total(proposed_runtime, index)
            totals[level] = {
                'units': 'vehicles' if level == 'V' else 'persons',
                'baseline': baseline_total,
                'proposed': proposed_total,
                'avoided': (
                    baseline_total - proposed_total
                    if baseline_total is not None and proposed_total is not None
                    else None
                ),
                'reduction_rate': (
                    (baseline_total - proposed_total) / baseline_total
                    if baseline_total not in (None, 0) and proposed_total is not None
                    else None
                ),
            }
        strategy = run.strategy
        comparisons.append({
            'run_id': run.pk,
            'strategy_id': run.strategy_id,
            'strategy_name': str(strategy) if strategy is not None else 'Explicit CMF',
            'baseline_id': run.baseline_id,
            'created_at': run.created_at,
            'calculation_fingerprint': run.calculation_fingerprint,
            'reproducibility': scenario_reproducibility(run),
            'totals': totals,
            'warnings': run.warnings,
        })
    return {
        'baseline_id': runs[0].baseline_id,
        'run_count': len(comparisons),
        'levels': list(levels),
        'comparisons': comparisons,
    }
