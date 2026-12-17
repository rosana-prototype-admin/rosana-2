"""Executable Rev1G acceptance fixture from the developer manual's Example C."""

from types import SimpleNamespace

from .engine import HUMAN_PRIMARY_SHAPE
from .services import evaluate_p0


HELMET_ACCEPTANCE_FIXTURE = {
    'id': 'rev1g-example-c-motorcycle-helmet',
    'source': 'Rosana Developer Manual CMF Application Rev1G Cohort, Example C',
    'tolerance': 1e-9,
    'inputs': {
        'ir0': 0.60,
        'ir1': 0.95,
        'human_af': 0.40,
        'vehicle_af': 1.0,
        'severity_only': True,
        'conserve_n': True,
    },
    'expected': {
        'bcc': 100.0,
        'acc': 40.0,
        'ccc': -10.0,
        'pcc': 90.0,
        'f0': 0.70,
        'f1': 0.525,
        'effective_cmf': 0.75,
    },
}


def _constant_catalog_strategy(cmf_value=0.50):
    rows = [
        SimpleNamespace(
            travel_mode=mode,
            severity=severity,
            coefficient_a=0.0,
            coefficient_b=0.0,
            coefficient_c=cmf_value,
        )
        for mode in range(1, 6)
        for severity in ('K', 'A', 'B', 'C', 'U', 'N', 'V')
    ]
    return SimpleNamespace(
        intervention_type=SimpleNamespace(
            cmf=SimpleNamespace(
                code='acceptance-helmet-cmf',
                title='Acceptance helmet CMF',
                metadata=SimpleNamespace(cmf_math='Q'),
                coefficients=SimpleNamespace(all=lambda: rows),
            )
        )
    )


def run_helmet_acceptance_fixture():
    human = [
        [[0.0 for _ in range(HUMAN_PRIMARY_SHAPE[2])] for _ in range(HUMAN_PRIMARY_SHAPE[1])]
        for _ in range(HUMAN_PRIMARY_SHAPE[0])
    ]
    # Mode 2 / severity B / first cohort: 100 annual motorcyclist casualties.
    human[1][2][0] = 100.0
    baseline = SimpleNamespace(human_primary=human, vehicle_primary=[0.0] * 5)
    return evaluate_p0(
        baseline,
        dict(HELMET_ACCEPTANCE_FIXTURE['inputs']),
        strategy=_constant_catalog_strategy(),
    )
