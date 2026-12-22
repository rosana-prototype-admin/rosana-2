"""Explicit CMF applicability factors; no joint ModCode inference."""

from .models import CMFMetadata


APPLICABILITY_SHAPE = (5, 7)  # travel mode x K/A/B/C/U/N/V


def validate_applicability_factors(value):
    if value in (None, []):
        return []
    if not isinstance(value, list) or len(value) != APPLICABILITY_SHAPE[0]:
        raise ValueError('applicability_factors must have shape (5, 7).')
    for row in value:
        if not isinstance(row, list) or len(row) != APPLICABILITY_SHAPE[1]:
            raise ValueError('applicability_factors must have shape (5, 7).')
        for factor in row:
            if factor is not None and (isinstance(factor, bool) or not isinstance(factor, (int, float)) or not 0 <= factor <= 1):
                raise ValueError('Applicability factors must be numbers between 0 and 1 or null.')
    return value


def catalog_applicability(cmf):
    """Return human and vehicle factors from an explicit catalog matrix."""
    metadata = CMFMetadata.objects.filter(cmf_id=cmf.pk).first()
    matrix = getattr(metadata, 'applicability_factors', None) if metadata else None
    if not matrix:
        return None
    validate_applicability_factors(matrix)
    human = []
    for mode in range(5):
        human.append([matrix[mode][severity] for severity in range(6)])
    vehicle = [matrix[mode][6] for mode in range(5)]
    return human, vehicle
