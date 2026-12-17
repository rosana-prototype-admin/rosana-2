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
    effective_cmf,
    pack,
)
from .models import BaselineCount, BaselineDataset


REQUIRED_SEVERITIES = ('K', 'A', 'B', 'C')
OPTIONAL_HUMAN_SEVERITIES = ('U', 'N')
HUMAN_SEVERITIES = REQUIRED_SEVERITIES + OPTIONAL_HUMAN_SEVERITIES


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


def evaluate_p0(baseline, inputs):
    """Evaluate one supported constant-CMF Rev1G scenario on the server."""
    human_bcc, vehicle_bcc = _baseline_primary(baseline)
    ir0 = inputs.get('ir0', 0)
    ir1 = inputs.get('ir1', 1)
    cmf0 = inputs.get('cmf0', 1)
    cmf1 = inputs.get('cmf1', 1)
    ecmf = effective_cmf(ir0, ir1, cmf0, cmf1)
    f0 = 1 if ir0 == 0 else 1 + ir0 * (cmf0 - 1)
    f1 = 1 if ir1 == 0 else 1 + ir1 * (cmf1 - 1)
    vehicle_ecmf = inputs.get('vehicle_ecmf', ecmf)
    if not _is_number(vehicle_ecmf) or vehicle_ecmf < 0:
        raise AnalyticsValidationError('Vehicle ECMF must be a non-negative number.')

    human_af = inputs.get('human_af', 1)
    vehicle_af = inputs.get('vehicle_af', 1)
    _validate_factor(human_af, 'Human AF', minimum=0, maximum=1)
    _validate_factor(vehicle_af, 'Vehicle AF', minimum=0, maximum=1, vehicle=True)

    human_acc = cellwise(human_bcc, human_af, 1)
    vehicle_acc = cellwise(vehicle_bcc, vehicle_af, 1)
    human_ccc = cellwise(human_acc, 1, ecmf - 1)
    vehicle_ccc = cellwise(vehicle_acc, 1, vehicle_ecmf - 1)

    if inputs.get('severity_only', False) and inputs.get('conserve_n', True):
        human_ccc = conserve_n(human_ccc)
        vehicle_ccc = [0 for _ in range(5)]

    human_pcc = add_arrays(human_bcc, human_ccc)
    vehicle_pcc = _add_vehicle(vehicle_bcc, vehicle_ccc)
    unavailable = _unavailable_categories(human_bcc, vehicle_bcc)
    warnings = [
        f'{category} baseline counts are unavailable; affected output cells remain unavailable.'
        for category in unavailable
    ]

    bcc = _primary_output(human_bcc, vehicle_bcc)
    acc = _primary_output(human_acc, vehicle_acc)
    ccc = _primary_output(human_ccc, vehicle_ccc, allow_negative=True)
    pcc = _primary_output(human_pcc, vehicle_pcc)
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
        'unavailable_categories': unavailable,
        'warnings': warnings,
    }
