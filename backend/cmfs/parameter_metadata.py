"""Shared defaults and normalization for Strategy analysis parameters."""


COMMON_PARAMETERS = (
    {
        'key': 'ir0', 'label': 'Existing implementation rate', 'units': 'fraction',
        'type': 'number', 'required': True, 'default': 0.0, 'minimum': 0.0, 'maximum': 1.0,
        'help_text': 'Share of eligible exposure treated in the existing condition.',
    },
    {
        'key': 'ir1', 'label': 'Proposed implementation rate', 'units': 'fraction',
        'type': 'number', 'required': True, 'default': 1.0, 'minimum': 0.0, 'maximum': 1.0,
        'help_text': 'Share of eligible exposure treated in the proposed condition.',
    },
    {
        'key': 'human_af', 'label': 'Human applicable fraction', 'units': 'fraction',
        'type': 'number', 'required': True, 'default': 1.0, 'minimum': 0.0, 'maximum': 1.0,
    },
    {
        'key': 'vehicle_af', 'label': 'Vehicle applicable fraction', 'units': 'fraction',
        'type': 'number', 'required': True, 'default': 1.0, 'minimum': 0.0, 'maximum': 1.0,
    },
)


def _requires_predictor(cmf):
    metadata = getattr(cmf, 'metadata', None)
    if metadata and getattr(metadata, 'cmf_math', 'Q') != 'Q':
        return True
    coefficients = getattr(cmf, 'coefficients', None)
    if coefficients is None:
        return False
    for cell in coefficients.all():
        a = float(cell.coefficient_a)
        b = float(cell.coefficient_b)
        c = float(cell.coefficient_c)
        # Legacy catalog tables store a constant Q value in B with A=C=0.
        if a == 0 and c == 0:
            continue
        if a != 0 or b != 0:
            return True
    return False


def get_parameter_metadata(cmf):
    """Return explicit metadata, or safe defaults for older CMF records."""
    metadata = getattr(cmf, 'metadata', None)
    explicit = getattr(metadata, 'parameter_metadata', None) if metadata else None
    parameters = [dict(parameter) for parameter in explicit] if explicit else [
        dict(parameter) for parameter in COMMON_PARAMETERS
    ]
    if _requires_predictor(cmf) and not {'ti0', 'ti1'}.issubset({item['key'] for item in parameters}):
        parameters.extend([
            {
                'key': 'ti0', 'label': 'Existing treatment intensity',
                'units': 'source-defined', 'type': 'number', 'required': True,
                'minimum': 0.0,
            },
            {
                'key': 'ti1', 'label': 'Proposed treatment intensity',
                'units': 'source-defined', 'type': 'number', 'required': True,
                'minimum': 0.0,
            },
        ])
    return parameters
