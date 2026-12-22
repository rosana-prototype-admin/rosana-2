"""Read-time validation and provenance reporting for CMFs."""

from .config import CMF_MOD_CODE_OPTIONS, CMF_UPPER_LIMIT
from .applicability import validate_applicability_factors
from .models import CMFMetadata, CMFCoefficient


LOOKUP_FIELDS = ('mod_code1', 'mod_code2', 'mod_code3', 'mod_code4', 'mod_code5')
REQUIRED_METADATA_FIELDS = ('cmf_group1', 'cmf_math')
SEVERITIES = ('K', 'A', 'B', 'C', 'U', 'N', 'V')


def validate_cmf(cmf):
    """Return structural, lookup, and evidence validation for one CMF."""
    metadata = CMFMetadata.objects.filter(cmf_id=cmf.pk).first()
    issues = []
    warnings = []
    lookup = {}

    if metadata is None:
        issues.append('CMF metadata is missing.')
    else:
        for field in REQUIRED_METADATA_FIELDS:
            if not getattr(metadata, field, None):
                issues.append(f'{field} is required.')
        for index, field in enumerate(LOOKUP_FIELDS, start=1):
            value = getattr(metadata, field, '')
            allowed = CMF_MOD_CODE_OPTIONS[f'ModCode{index}']
            valid = value in allowed
            lookup[field] = {'value': value, 'valid': valid}
            if not valid:
                issues.append(f'{field} has an invalid lookup code: {value or "(blank)"}.')

        if metadata.evidence_status != CMFMetadata.EvidenceStatus.VALIDATED:
            warnings.append(
                f'Evidence status is {metadata.evidence_status}; this CMF is not marked validated.'
            )
        if metadata.evidence_status == CMFMetadata.EvidenceStatus.VALIDATED and not metadata.reference_condition:
            issues.append('Validated evidence requires a reference condition.')
        if not isinstance(metadata.calibration_domain, dict) or not metadata.calibration_domain:
            warnings.append('Calibration domain is not documented.')
        if metadata.applicability_factors:
            try:
                validate_applicability_factors(metadata.applicability_factors)
            except ValueError as exc:
                issues.append(str(exc))

    rows = list(
        CMFCoefficient.objects.filter(cmf_id=cmf.pk)
        .values('travel_mode', 'severity', 'coefficient_a', 'coefficient_b', 'coefficient_c')
    )
    expected = {(mode, severity) for mode in range(1, 6) for severity in SEVERITIES}
    actual = {(row['travel_mode'], row['severity']) for row in rows}
    missing = expected - actual
    unexpected = actual - expected
    if missing:
        issues.append(f'Missing {len(missing)} required coefficient cells.')
    if unexpected:
        issues.append(f'Found {len(unexpected)} coefficient cells outside the catalog shape.')
    invalid_values = []
    for row in rows:
        for field in ('coefficient_a', 'coefficient_b', 'coefficient_c'):
            value = row[field]
            if value is None or value < 0 or value > float(CMF_UPPER_LIMIT):
                invalid_values.append((row['travel_mode'], row['severity'], field))
    if invalid_values:
        issues.append(f'{len(invalid_values)} coefficient values are outside the allowed range.')

    return {
        'status': 'valid' if not issues else 'invalid',
        'ready_for_analysis': not issues,
        'issues': issues,
        'warnings': warnings,
        'lookup': lookup,
        'coefficients': {
            'total': len(rows),
            'expected': len(expected),
            'missing': len(missing),
            'invalid_values': len(invalid_values),
        },
        'evidence': {
            'status': metadata.evidence_status if metadata else CMFMetadata.EvidenceStatus.UNKNOWN,
            'reference_condition': metadata.reference_condition if metadata else '',
            'calibration_domain': metadata.calibration_domain if metadata else {},
            'applicability_factors': metadata.applicability_factors if metadata else [],
        },
    }
