from .engine import (
    AnalyticsValidationError,
    _coerce_primary,
    _factor_at,
    cellwise,
    conserve_n,
    effective_cmf,
    pack,
)


def _add(left, right):
    if left is None or right is None:
        return None
    return left + right


def _add_arrays(left, right):
    return [
        [
            [
                [_add(left[m][a][g][s], right[m][a][g][s]) for s in range(7)]
                for g in range(5)
            ]
            for a in range(7)
        ]
        for m in range(5)
    ]


def _scale_vector(values, factor):
    return [None if value is None else value * factor for value in values]


def _unavailable_categories(primary):
    unavailable = []
    for index, label in enumerate(('K', 'A', 'B', 'C', 'U', 'N', 'V')):
        if any(primary[m][a][g][index] is None for m in range(5) for a in range(7) for g in range(5)):
            unavailable.append(label)
    return unavailable


def _validate_factor(value, label, minimum=0, maximum=None):
    for m in range(5):
        for a in range(7):
            for g in range(5):
                for s in range(7):
                    factor = _factor_at(value, m, a, g, s)
                    if factor < minimum or (maximum is not None and factor > maximum):
                        upper = f' and at most {maximum}' if maximum is not None else ''
                        raise AnalyticsValidationError(f'{label} must be at least {minimum}{upper}.')


def evaluate_p0(baseline, inputs):
    """Evaluate the initial constant-CMF P0 contract for one baseline."""
    ir0 = inputs.get('ir0', 0)
    ir1 = inputs.get('ir1', 1)
    cmf0 = inputs.get('cmf0', 1)
    cmf1 = inputs.get('cmf1', 1)
    ecmf = effective_cmf(ir0, ir1, cmf0, cmf1)
    af = inputs.get('human_af', 1)
    vehicle_af = inputs.get('vehicle_af', 1)
    vehicle_ecmf = inputs.get('vehicle_ecmf', ecmf)
    _validate_factor(af, 'Human AF', minimum=0, maximum=1)
    _validate_factor(vehicle_af, 'Vehicle AF', minimum=0, maximum=1)
    if not isinstance(vehicle_ecmf, (int, float)) or vehicle_ecmf < 0:
        raise AnalyticsValidationError('Vehicle ECMF must be a non-negative number.')

    combined = getattr(baseline, 'primary_counts', None)
    if combined:
        bcc_primary = combined
        acc_primary = cellwise(bcc_primary, af, 1)
        ccc_primary = cellwise(acc_primary, 1, ecmf - 1)
        if inputs.get('severity_only', False) and inputs.get('conserve_n', True):
            ccc_primary = conserve_n(ccc_primary)
        pcc_primary = _add_arrays(bcc_primary, ccc_primary)
        return {
            'bcc': pack(bcc_primary),
            'acc': pack(acc_primary),
            'ccc': pack(ccc_primary, allow_negative=True),
            'pcc': pack(pcc_primary),
            'effective_cmf': ecmf,
            'unavailable_categories': _unavailable_categories(bcc_primary),
            'warnings': [
                f'{category} baseline counts are unavailable; affected output cells remain unavailable.'
                for category in _unavailable_categories(bcc_primary)
            ],
        }

    # Legacy records used a human array plus one V value per mode.
    bcc_primary = _coerce_primary(baseline.human_primary, baseline.vehicle_primary)
    acc_primary = cellwise(bcc_primary, af, 1)
    ccc_primary = cellwise(acc_primary, 1, ecmf - 1)
    if inputs.get('severity_only', False) and inputs.get('conserve_n', True):
        ccc_primary = conserve_n(ccc_primary)
    pcc_primary = _add_arrays(bcc_primary, ccc_primary)

    unavailable = _unavailable_categories(bcc_primary)
    warnings = [
        f'{category} baseline counts are unavailable; affected output cells remain unavailable.'
        for category in unavailable
    ]
    return {
        'bcc': pack(bcc_primary),
        'acc': pack(acc_primary),
        'ccc': pack(ccc_primary, allow_negative=True),
        'pcc': pack(pcc_primary),
        'effective_cmf': ecmf,
        'unavailable_categories': unavailable,
        'warnings': warnings,
    }
