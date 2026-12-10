"""Small, dependency-free implementation of the CMF count contract.

The public functions in this module deliberately use ordinary Python lists so
the first prototype does not require a numerical-computing dependency.  JSON
and API payloads can therefore use the same representation as the calculation
engine.  ``None`` means unavailable; it is never silently converted to zero.
"""

import math
from numbers import Real


FULL_SHAPE = (6, 8, 6, 8)
HUMAN_PRIMARY_SHAPE = (5, 7, 5, 6)
VEHICLE_PRIMARY_SHAPE = (5,)
LEVELS = ('K', 'A', 'B', 'C', 'U', 'N')
CONSERVATION_LEVELS = range(5)  # K/A/B/C/U; N is reconstructed separately.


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


def _validate_primary(human, vehicle, allow_negative=False):
    _validate_shape(human, HUMAN_PRIMARY_SHAPE, 'human primary counts')
    _validate_shape(vehicle, VEHICLE_PRIMARY_SHAPE, 'vehicle primary counts')
    for m in range(5):
        for a in range(7):
            for g in range(5):
                for s in range(6):
                    _validate_cell(human[m][a][g][s], 'human primary count', allow_negative=allow_negative)
        _validate_cell(vehicle[m], 'vehicle primary count', allow_negative=allow_negative)


def _sum(values):
    if any(value is None for value in values):
        return None
    return sum(values)


def _same(left, right):
    if left is None or right is None:
        return left is right
    return math.isclose(float(left), float(right), rel_tol=1e-9, abs_tol=1e-9)


def _factor_at(value, m, a, g, s):
    """Read a scalar, mode vector, level vector, mode-level matrix, or tensor."""
    if _is_number(value):
        return float(value)
    if not isinstance(value, list):
        raise AnalyticsValidationError('A CMF factor must be a number or a supported list shape.')
    if len(value) == 6 and all(_is_number(item) for item in value):
        return float(value[s])
    if len(value) == 5 and all(_is_number(item) for item in value):
        return float(value[m])
    if len(value) == 5 and all(isinstance(item, list) and len(item) == 6 for item in value):
        if all(_is_number(item) for row in value for item in row):
            return float(value[m][s])
    try:
        _validate_shape(value, HUMAN_PRIMARY_SHAPE, 'CMF factor')
    except AnalyticsValidationError as exc:
        raise AnalyticsValidationError(
            'A CMF factor must be scalar, mode-shaped, level-shaped, mode-level-shaped, or full human-shaped.'
        ) from exc
    result = value[m][a][g][s]
    if result is None or not _is_number(result):
        raise AnalyticsValidationError('CMF factors must contain finite numbers.')
    return float(result)


def aggregate_human(human):
    """Build the six-dimensional full human tensor from primary cells."""
    _validate_shape(human, HUMAN_PRIMARY_SHAPE, 'human primary counts')
    full = _nested(FULL_SHAPE, 0)
    for m in range(6):
        modes = range(1, 6) if m == 0 else (m,)
        for a in range(8):
            ages = range(1, 8) if a == 0 else (a,)
            for g in range(6):
                genders = range(1, 6) if g == 0 else (g,)
                for s in range(1, 7):
                    values = [human[mode - 1][age - 1][gender - 1][s - 1]
                              for mode in modes for age in ages for gender in genders]
                    full[m][a][g][s] = _sum(values)

    # Level zero is the K/A/B/C/U total. N is intentionally excluded.
    for m in range(6):
        for a in range(8):
            for g in range(6):
                full[m][a][g][0] = _sum(full[m][a][g][s] for s in range(1, 6))
    return full


def pack(human, vehicle, allow_negative=False):
    """Return a validated full tensor with structural cells and aggregates."""
    _validate_primary(human, vehicle, allow_negative=allow_negative)
    full = aggregate_human(human)
    for m in range(1, 6):
        full[m][0][0][7] = vehicle[m - 1]
    full[0][0][0][7] = _sum(vehicle)
    return full


def unpack(full):
    """Validate and return ``(human_primary, vehicle_primary)``."""
    validate_full(full)
    human = _nested(HUMAN_PRIMARY_SHAPE)
    vehicle = [None] * 5
    for m in range(1, 6):
        for a in range(1, 8):
            for g in range(1, 6):
                for s in range(1, 7):
                    human[m - 1][a - 1][g - 1][s - 1] = full[m][a][g][s]
        vehicle[m - 1] = full[m][0][0][7]
    return human, vehicle


def validate_full(full):
    """Reject malformed, negative, inconsistent, or non-zero structural cells."""
    _validate_shape(full, FULL_SHAPE, 'full count tensor')
    for m in range(6):
        for a in range(8):
            for g in range(6):
                for s in range(8):
                    # Every s=0..6 cell is a valid human count, including
                    # aggregates. Only the V column has structural cells.
                    is_human = s < 7
                    is_vehicle = s == 7 and ((m > 0 and a == 0 and g == 0) or (m == 0 and a == 0 and g == 0))
                    if is_human or is_vehicle:
                        _validate_cell(full[m][a][g][s], 'full count cell')
                    elif full[m][a][g][s] != 0:
                        raise AnalyticsValidationError('Structural full-tensor cells must be exactly zero.')
    # Avoid recursive validation while checking aggregate consistency.
    human = _nested(HUMAN_PRIMARY_SHAPE)
    vehicle = [None] * 5
    for m in range(1, 6):
        for a in range(1, 8):
            for g in range(1, 6):
                for s in range(1, 7):
                    human[m - 1][a - 1][g - 1][s - 1] = full[m][a][g][s]
        vehicle[m - 1] = full[m][0][0][7]
    expected = pack(human, vehicle)
    for m in range(6):
        for a in range(8):
            for g in range(6):
                for s in range(8):
                    if not _same(full[m][a][g][s], expected[m][a][g][s]):
                        raise AnalyticsValidationError('Full tensor aggregates do not match primary cells.')
    return True


def cellwise(human, first, second):
    """Apply ``human * first * second`` while preserving null cells."""
    _validate_shape(human, HUMAN_PRIMARY_SHAPE, 'human primary counts')
    result = _nested(HUMAN_PRIMARY_SHAPE)
    for m in range(5):
        for a in range(7):
            for g in range(5):
                for s in range(6):
                    value = human[m][a][g][s]
                    if value is None:
                        result[m][a][g][s] = None
                    else:
                        result[m][a][g][s] = value * _factor_at(first, m, a, g, s) * _factor_at(second, m, a, g, s)
    return result


def evaluate_cmf(coefficients, math_form, x):
    """Evaluate one CMF coefficient triplet using the configured function."""
    if not isinstance(coefficients, (list, tuple)) or len(coefficients) != 3:
        raise AnalyticsValidationError('CMF coefficients must be [a, b, c].')
    if not all(_is_number(item) for item in coefficients) or not _is_number(x):
        raise AnalyticsValidationError('CMF coefficients and x must be finite numbers.')
    a, b, c = (float(item) for item in coefficients)
    x = float(x)
    form = str(math_form).upper()
    if form == 'E':
        result = a * math.exp(b * x) + c
    elif form == 'L':
        if x <= 0:
            raise AnalyticsValidationError('Logarithmic CMFs require x > 0.')
        result = a + b * math.log(x)
    elif form == 'P':
        if x < 0 or (x == 0 and b < 0):
            raise AnalyticsValidationError('Power CMFs require a valid non-negative x domain.')
        result = a * (x ** b) + c
    elif form == 'Q':
        result = a * x * x + b * x + c
    else:
        raise AnalyticsValidationError(f'Unsupported CMF math form: {math_form}.')
    if not math.isfinite(result) or result < 0:
        raise AnalyticsValidationError('The CMF result must be finite and non-negative.')
    return result


def effective_cmf(ir0, ir1, cmf0, cmf1):
    """Return ``F1/F0`` for one implementation-rate transition."""
    for value in (ir0, ir1, cmf0, cmf1):
        if not _is_number(value):
            raise AnalyticsValidationError('IR and CMF values must be finite numbers.')
    if not 0 <= ir0 <= 1 or not 0 <= ir1 <= 1:
        raise AnalyticsValidationError('Implementation rates must be between 0 and 1.')
    if cmf0 < 0 or cmf1 < 0:
        raise AnalyticsValidationError('CMF values must be non-negative.')
    f0 = (1 - ir0) + ir0 * cmf0
    f1 = (1 - ir1) + ir1 * cmf1
    if f0 <= 0 or f1 < 0:
        raise AnalyticsValidationError('Implementation-rate transition produced an invalid factor.')
    return f1 / f0


def conserve_n(changes):
    """Set severity-only N changes to the negative of K/A/B/C/U changes.

    This is intentionally opt-in.  Prevention and combined strategies cannot
    use this helper without an additional count-allocation specification.
    """
    _validate_shape(changes, HUMAN_PRIMARY_SHAPE, 'human change array')
    result = _nested(HUMAN_PRIMARY_SHAPE)
    for m in range(5):
        for a in range(7):
            for g in range(5):
                for s in range(6):
                    result[m][a][g][s] = changes[m][a][g][s]
    for m in range(5):
        for a in range(7):
            for g in range(5):
                values = [changes[m][a][g][s] for s in CONSERVATION_LEVELS]
                result[m][a][g][5] = None if any(value is None for value in values) else -sum(values)
    return result
