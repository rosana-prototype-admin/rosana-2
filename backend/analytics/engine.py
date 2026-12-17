"""Revision 1G casualty-count and CMF calculation primitives.

The calculation contract uses ordinary Python lists so API and database JSON
can share the same representation without requiring NumPy. ``None`` is the
JSON representation of an unavailable value; structural cells are zero.
"""

import math
from numbers import Real


RUNTIME_SHAPE = (6, 8, 36)
PREPARATION_SHAPE = (6, 8, 48)
REV1F_SHAPE = (6, 8, 6, 8)
HUMAN_PRIMARY_SHAPE = (5, 6, 35)
VEHICLE_PRIMARY_SHAPE = (5,)
PRIMARY_SHAPE = HUMAN_PRIMARY_SHAPE  # compatibility name for human callers
LEGACY_HUMAN_PRIMARY_SHAPE = (5, 7, 5, 6)
LEGACY_COMBINED_PRIMARY_SHAPE = (5, 7, 5, 7)
LEVELS = ('K', 'A', 'B', 'C', 'U', 'N', 'V')
HUMAN_LEVELS = LEVELS[:6]
CONSERVATION_LEVELS = range(5)  # K/A/B/C/U
TOLERANCE = 1e-9


class AnalyticsValidationError(ValueError):
    """Raised when a count array or CMF input violates the contract."""


def _nested(shape, value=None):
    if not shape:
        return value
    return [_nested(shape[1:], value) for _ in range(shape[0])]


def _is_number(value):
    return isinstance(value, Real) and not isinstance(value, bool) and math.isfinite(float(value))


def _validate_shape(value, shape, label):
    if not isinstance(value, list) or len(value) != shape[0]:
        raise AnalyticsValidationError(f'{label} must have shape {shape}.')
    if len(shape) > 1:
        for item in value:
            _validate_shape(item, shape[1:], label)


def _validate_cell(value, label, allow_null=True, allow_negative=False):
    if value is None:
        if allow_null:
            return
        raise AnalyticsValidationError(f'{label} cannot be null.')
    if not _is_number(value) or (not allow_negative and float(value) < 0):
        qualifier = 'number' if allow_negative else 'non-negative number'
        raise AnalyticsValidationError(f'{label} must be a finite {qualifier} or null.')


def _validate_primary_shape(human, vehicle, label='primary cells', allow_negative=False):
    _validate_shape(human, HUMAN_PRIMARY_SHAPE, f'{label} human')
    _validate_shape(vehicle, VEHICLE_PRIMARY_SHAPE, f'{label} vehicle')
    for mode in range(5):
        for severity in range(6):
            for cohort_index in range(35):
                _validate_cell(
                    human[mode][severity][cohort_index],
                    f'{label} human cell',
                    allow_negative=allow_negative,
                )
        _validate_cell(vehicle[mode], f'{label} vehicle cell', allow_negative=allow_negative)


def _old_human_vehicle_to_rev1g(human, vehicle):
    """Convert the explicit pre-Rev1G human/vehicle JSON fields.

    The old combined 25-cell Site representation is intentionally not guessed
    or converted here.
    """
    _validate_shape(human, LEGACY_HUMAN_PRIMARY_SHAPE, 'legacy human primary')
    _validate_shape(vehicle, VEHICLE_PRIMARY_SHAPE, 'legacy vehicle primary')
    converted_human = _nested(HUMAN_PRIMARY_SHAPE)
    for mode in range(5):
        for age in range(7):
            for gender in range(5):
                cohort_index = 5 * age + gender
                for severity in range(6):
                    converted_human[mode][severity][cohort_index] = human[mode][age][gender][severity]
    return converted_human, list(vehicle)


def validate_legacy_combined(primary):
    """Validate the old combined JSON field without treating it as Rev1G."""
    _validate_shape(primary, LEGACY_COMBINED_PRIMARY_SHAPE, 'legacy combined primary')
    for mode in range(5):
        for age in range(7):
            for gender in range(5):
                for severity in range(7):
                    _validate_cell(primary[mode][age][gender][severity], 'legacy combined cell')
    return True


def _coerce_primary(human, vehicle=None, allow_negative=False):
    """Return Rev1G human and vehicle primary cells."""
    if vehicle is not None:
        try:
            _validate_primary_shape(human, vehicle, allow_negative=allow_negative)
            return human, vehicle
        except AnalyticsValidationError:
            return _old_human_vehicle_to_rev1g(human, vehicle)
    _validate_shape(human, HUMAN_PRIMARY_SHAPE, 'human primary')
    return human, None


def _validate_primary(primary, vehicle=None, allow_negative=False):
    """Compatibility validator for new and explicitly split legacy inputs."""
    if vehicle is None:
        _validate_shape(primary, HUMAN_PRIMARY_SHAPE, 'human primary')
        for mode in range(5):
            for severity in range(6):
                for cohort_index in range(35):
                    _validate_cell(
                        primary[mode][severity][cohort_index],
                        'human primary cell',
                        allow_negative=allow_negative,
                    )
        return True
    human, vehicles = _coerce_primary(primary, vehicle)
    _validate_primary_shape(human, vehicles, allow_negative=allow_negative)
    return True


def cohort(age, gender):
    if not (1 <= age <= 7 and 1 <= gender <= 5):
        raise AnalyticsValidationError('Invalid cohort detail index.')
    return 5 * (age - 1) + gender


def _sum(values):
    values = list(values)
    if any(value is None for value in values):
        return None
    return sum(values)


def _same(left, right, tolerance=TOLERANCE):
    if left is None or right is None:
        return left is right
    return math.isclose(float(left), float(right), rel_tol=tolerance, abs_tol=tolerance)


def pack(human, vehicle, allow_negative=False):
    """Rebuild the Rev1G runtime tensor from independent primary cells."""
    human, vehicle = _coerce_primary(human, vehicle, allow_negative=allow_negative)
    _validate_primary_shape(human, vehicle, allow_negative=allow_negative)
    runtime = _nested(RUNTIME_SHAPE, 0)

    for mode in range(5):
        for severity in range(6):
            for cohort_index in range(35):
                runtime[mode + 1][severity + 1][cohort_index + 1] = human[mode][severity][cohort_index]
        runtime[mode + 1][7][0] = vehicle[mode]

    for severity in range(1, 7):
        for cohort_index in range(1, 36):
            runtime[0][severity][cohort_index] = _sum(
                runtime[mode][severity][cohort_index] for mode in range(1, 6)
            )
    for mode in range(6):
        for severity in range(1, 7):
            runtime[mode][severity][0] = _sum(runtime[mode][severity][cohort] for cohort in range(1, 36))
    for mode in range(6):
        for cohort_index in range(36):
            runtime[mode][0][cohort_index] = _sum(
                runtime[mode][severity][cohort_index] for severity in range(1, 6)
            )
    runtime[0][7][0] = _sum(vehicle)
    return runtime


def validate_full(runtime, allow_negative=False):
    """Validate shape, values, structural cells, and rebuilt aggregates."""
    _validate_shape(runtime, RUNTIME_SHAPE, 'runtime count tensor')
    for mode in range(6):
        for severity in range(8):
            for cohort_index in range(36):
                _validate_cell(
                    runtime[mode][severity][cohort_index],
                    'runtime count cell',
                    allow_negative=allow_negative,
                )

    human = _nested(HUMAN_PRIMARY_SHAPE)
    vehicle = [runtime[mode][7][0] for mode in range(1, 6)]
    for mode in range(1, 6):
        for severity in range(1, 7):
            for cohort_index in range(1, 36):
                human[mode - 1][severity - 1][cohort_index - 1] = runtime[mode][severity][cohort_index]
    expected = pack(human, vehicle, allow_negative=allow_negative)
    for mode in range(6):
        for severity in range(8):
            for cohort_index in range(36):
                if not _same(runtime[mode][severity][cohort_index], expected[mode][severity][cohort_index]):
                    raise AnalyticsValidationError(
                        'Runtime aggregates or structural cells do not match primary cells.'
                    )
    return True


def unpack(runtime):
    """Extract Rev1G human and vehicle primary cells from a validated tensor."""
    validate_full(runtime)
    human = _nested(HUMAN_PRIMARY_SHAPE)
    vehicle = [runtime[mode][7][0] for mode in range(1, 6)]
    for mode in range(1, 6):
        for severity in range(1, 7):
            for cohort_index in range(1, 36):
                human[mode - 1][severity - 1][cohort_index - 1] = runtime[mode][severity][cohort_index]
    return human, vehicle


def to_preparation(runtime):
    """Expand a validated runtime tensor to the 48-column preparation form."""
    human, vehicle = unpack(runtime)
    preparation = _nested((6, 8, 8, 6), 0)
    for mode in range(5):
        for severity in range(6):
            for age in range(7):
                for gender in range(5):
                    preparation[mode + 1][severity + 1][age + 1][gender + 1] = (
                        human[mode][severity][5 * age + gender]
                    )
    for severity in range(1, 7):
        for age in range(1, 8):
            for gender in range(1, 6):
                preparation[0][severity][age][gender] = _sum(
                    preparation[mode][severity][age][gender] for mode in range(1, 6)
                )
    for mode in range(6):
        for severity in range(1, 7):
            for gender in range(1, 6):
                preparation[mode][severity][0][gender] = _sum(
                    preparation[mode][severity][age][gender] for age in range(1, 8)
                )
            for age in range(8):
                preparation[mode][severity][age][0] = _sum(
                    preparation[mode][severity][age][gender] for gender in range(1, 6)
                )
    for mode in range(6):
        for age in range(8):
            for gender in range(6):
                preparation[mode][0][age][gender] = _sum(
                    preparation[mode][severity][age][gender] for severity in range(1, 6)
                )
    for mode in range(1, 6):
        preparation[mode][7][0][0] = vehicle[mode - 1]
    preparation[0][7][0][0] = _sum(vehicle)
    return [
        [
            [preparation[mode][severity][flat // 6][flat % 6] for flat in range(48)]
            for severity in range(8)
        ]
        for mode in range(6)
    ]


def from_preparation(preparation):
    """Convert a reconciled 48-column preparation tensor to runtime form."""
    _validate_shape(preparation, PREPARATION_SHAPE, 'preparation tensor')
    grid = _nested((6, 8, 8, 6))
    for mode in range(6):
        for severity in range(8):
            for flat_index in range(48):
                grid[mode][severity][flat_index // 6][flat_index % 6] = preparation[mode][severity][flat_index]
    human = _nested(HUMAN_PRIMARY_SHAPE)
    vehicle = [grid[mode][7][0][0] for mode in range(1, 6)]
    for mode in range(5):
        for severity in range(6):
            for age in range(7):
                for gender in range(5):
                    human[mode][severity][5 * age + gender] = (
                        grid[mode + 1][severity + 1][age + 1][gender + 1]
                    )
    runtime = pack(human, vehicle)
    expected = to_preparation(runtime)
    for mode in range(6):
        for severity in range(8):
            for age in range(8):
                for gender in range(6):
                    flat_index = age * 6 + gender
                    if not _same(preparation[mode][severity][flat_index], expected[mode][severity][flat_index]):
                        raise AnalyticsValidationError(
                            'Preparation aggregates or structural cells are unreconciled.'
                        )
    return runtime


def migrate_rev1f(old):
    """Transpose Revision 1F mode × age × gender × severity arrays."""
    _validate_shape(old, REV1F_SHAPE, 'Revision 1F tensor')
    preparation = _nested((6, 8, 8, 6))
    for mode in range(6):
        for age in range(8):
            for gender in range(6):
                for severity in range(8):
                    preparation[mode][severity][age][gender] = old[mode][age][gender][severity]
    flattened = [
        [
            [preparation[mode][severity][flat // 6][flat % 6] for flat in range(48)]
            for severity in range(8)
        ]
        for mode in range(6)
    ]
    return from_preparation(flattened)


def _factor_at(value, mode, severity, cohort_index, *, vehicle=False):
    if _is_number(value):
        return float(value)
    if value is None:
        return None
    if not isinstance(value, list):
        raise AnalyticsValidationError('A factor must be a number or a supported list shape.')
    if len(value) == 5 and all(item is None or _is_number(item) for item in value):
        return value[mode]
    if not vehicle:
        if len(value) == 6 and all(item is None or _is_number(item) for item in value):
            return value[severity]
        if len(value) == 35 and all(item is None or _is_number(item) for item in value):
            return value[cohort_index]
        if len(value) == 5 and all(isinstance(row, list) and len(row) == 6 for row in value):
            cell = value[mode][severity]
            return cell if cell is None or _is_number(cell) else None
        try:
            _validate_shape(value, HUMAN_PRIMARY_SHAPE, 'human factor')
            return value[mode][severity][cohort_index]
        except AnalyticsValidationError as exc:
            raise AnalyticsValidationError('Unsupported human factor shape.') from exc
    raise AnalyticsValidationError('Unsupported vehicle factor shape.')


def _multiply(value, first, second, mode, severity, cohort_index, vehicle=False):
    if value is None:
        return None
    left = _factor_at(first, mode, severity, cohort_index, vehicle=vehicle)
    right = _factor_at(second, mode, severity, cohort_index, vehicle=vehicle)
    if left == 0 or right == 0 or value == 0:
        return 0
    if left is None or right is None:
        return None
    if not _is_number(left) or not _is_number(right):
        raise AnalyticsValidationError('Factors must be finite numbers or null.')
    return value * left * right


def cellwise(primary, first, second=1):
    """Apply two factors cellwise while preserving unavailable values."""
    if isinstance(primary, list) and len(primary) == 5 and primary and isinstance(primary[0], list):
        _validate_shape(primary, HUMAN_PRIMARY_SHAPE, 'human primary')
        result = _nested(HUMAN_PRIMARY_SHAPE)
        for mode in range(5):
            for severity in range(6):
                for cohort_index in range(35):
                    result[mode][severity][cohort_index] = _multiply(
                        primary[mode][severity][cohort_index], first, second,
                        mode, severity, cohort_index,
                    )
        return result
    _validate_shape(primary, VEHICLE_PRIMARY_SHAPE, 'vehicle primary')
    return [_multiply(primary[mode], first, second, mode, 0, 0, vehicle=True) for mode in range(5)]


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


def applicability(q, demographic=1, other=1):
    """Build human and vehicle AF from validated mode/level and human factors."""
    _validate_shape(q, (5, 7), 'mode-level applicability')
    for mode in range(5):
        for level in range(7):
            _validate_cell(q[mode][level], 'applicability fraction', allow_null=True)
            if q[mode][level] is not None and not 0 <= q[mode][level] <= 1:
                raise AnalyticsValidationError('Applicability fractions must be between 0 and 1.')
    human = _nested(HUMAN_PRIMARY_SHAPE)
    vehicle = [q[mode][6] for mode in range(5)]
    for mode in range(5):
        for severity in range(6):
            for cohort_index in range(35):
                base = q[mode][severity]
                dem = _factor_at(demographic, mode, severity, cohort_index)
                extra = _factor_at(other, mode, severity, cohort_index)
                if base == 0 or dem == 0 or extra == 0:
                    human[mode][severity][cohort_index] = 0
                elif base is None or dem is None or extra is None:
                    human[mode][severity][cohort_index] = None
                else:
                    human[mode][severity][cohort_index] = base * dem * extra
    return human, vehicle


def evaluate_cmf(coefficients, math_form, x=None):
    """Evaluate one CMF triplet, including constant quadratic CMFs."""
    if not isinstance(coefficients, (list, tuple)) or len(coefficients) != 3:
        raise AnalyticsValidationError('CMF coefficients must be [a, b, c].')
    if not all(_is_number(item) for item in coefficients):
        raise AnalyticsValidationError('CMF coefficients must be finite numbers.')
    a, b, c = (float(item) for item in coefficients)
    form = str(math_form).upper()
    if form == 'Q' and a == 0 and b == 0:
        result = c
    else:
        if not _is_number(x):
            raise AnalyticsValidationError('Nonconstant CMFs require a finite predictor.')
        x = float(x)
        if form == 'E':
            result = a * math.exp(b * x) + c
        elif form == 'L' and x > 0:
            result = a + b * math.log(x)
        elif form == 'P' and x >= 0:
            result = a * (x ** b) + c
        elif form == 'Q':
            result = a * x * x + b * x + c
        else:
            raise AnalyticsValidationError(f'Unsupported CMF function or domain: {math_form}.')
    if not math.isfinite(result) or result < 0:
        raise AnalyticsValidationError('The CMF result must be finite and non-negative.')
    return result


def effective_cmf(ir0, ir1, cmf0, cmf1, active=True):
    """Return the common-reference proposed/existing risk ratio."""
    if not _is_number(ir0) or not _is_number(ir1) or not 0 <= ir0 <= 1 or not 0 <= ir1 <= 1:
        raise AnalyticsValidationError('Implementation rates must be between 0 and 1.')
    if not active:
        return 1
    if ir0 > 0 and (not _is_number(cmf0) or cmf0 < 0):
        raise AnalyticsValidationError('Existing active CMF must be non-negative.')
    if ir1 > 0 and (not _is_number(cmf1) or cmf1 < 0):
        raise AnalyticsValidationError('Proposed active CMF must be non-negative.')
    factor0 = 1 if ir0 == 0 else 1 + ir0 * (cmf0 - 1)
    factor1 = 1 if ir1 == 0 else 1 + ir1 * (cmf1 - 1)
    if factor0 <= 0 or not math.isfinite(factor1) or factor1 < 0:
        raise AnalyticsValidationError('Implementation-rate transition produced an invalid factor.')
    return factor1 / factor0


def conserve_n(changes):
    """Set human severity-only N change to the negative K/A/B/C/U change."""
    _validate_shape(changes, HUMAN_PRIMARY_SHAPE, 'human change cells')
    result = [[list(row) for row in mode] for mode in changes]
    for mode in range(5):
        for cohort_index in range(35):
            values = [changes[mode][severity][cohort_index] for severity in CONSERVATION_LEVELS]
            result[mode][5][cohort_index] = None if any(value is None for value in values) else -sum(values)
    return result


def set_delta_n(baseline_human, ccc_human, delta_n):
    """Set an independently supported N change for prevention/combined effects."""
    _validate_shape(baseline_human, HUMAN_PRIMARY_SHAPE, 'human baseline cells')
    _validate_shape(ccc_human, HUMAN_PRIMARY_SHAPE, 'human change cells')
    if _is_number(delta_n):
        delta_n = [[delta_n for _ in range(35)] for _ in range(5)]
    elif isinstance(delta_n, list) and len(delta_n) == 5 and all(
        item is None or _is_number(item) for item in delta_n
    ):
        delta_n = [[item for _ in range(35)] for item in delta_n]
    else:
        _validate_shape(delta_n, (5, 35), 'delta_n')
    result = [[list(row) for row in mode] for mode in ccc_human]
    for mode in range(5):
        for cohort_index in range(35):
            value = delta_n[mode][cohort_index]
            if value is not None and not _is_number(value):
                raise AnalyticsValidationError('delta_n must contain finite numbers or null.')
            result[mode][5][cohort_index] = value
    return result


def add_arrays(left, right):
    return [
        [
            [
                None if left[mode][severity][cohort] is None or right[mode][severity][cohort] is None
                else left[mode][severity][cohort] + right[mode][severity][cohort]
                for cohort in range(35)
            ]
            for severity in range(6)
        ]
        for mode in range(5)
    ]
