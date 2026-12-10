from types import SimpleNamespace

from django.test import SimpleTestCase

from .engine import (
    AnalyticsValidationError,
    HUMAN_PRIMARY_SHAPE,
    cellwise,
    evaluate_cmf,
    pack,
    validate_full,
)
from .services import evaluate_p0


def empty_human():
    return [
        [
            [[0 for _ in range(6)] for _ in range(5)]
            for _ in range(7)
        ]
        for _ in range(5)
    ]


class CountContractTests(SimpleTestCase):
    def test_pack_rebuilds_aggregates_and_vehicle_cells(self):
        human = empty_human()
        human[0][0][0][0] = 2
        human[1][1][1][5] = None
        full = pack(human, [1, 2, 3, 4, 5])

        self.assertEqual(full[1][1][1][1], 2)
        self.assertIsNone(full[2][2][2][6])
        self.assertEqual(full[1][0][0][7], 1)
        self.assertEqual(full[0][0][0][7], 15)
        self.assertTrue(validate_full(full))

    def test_structural_cells_must_be_zero(self):
        human = empty_human()
        full = pack(human, [0, 0, 0, 0, 0])
        full[1][0][1][1] = 1
        with self.assertRaises(AnalyticsValidationError):
            validate_full(full)

    def test_cellwise_preserves_null_and_applies_factors(self):
        human = empty_human()
        human[0][0][0][0] = 100
        human[0][0][0][5] = None
        result = cellwise(human, 0.4, 0.75)
        self.assertEqual(result[0][0][0][0], 30)
        self.assertIsNone(result[0][0][0][5])

    def test_cmf_functions_and_domains(self):
        self.assertEqual(evaluate_cmf([0, 0, 0.75], 'Q', 123), 0.75)
        self.assertAlmostEqual(evaluate_cmf([1, 1, 0], 'E', 0), 1)
        with self.assertRaises(AnalyticsValidationError):
            evaluate_cmf([1, 1, 0], 'L', 0)

    def test_p0_severity_only_reconstructs_n(self):
        human = empty_human()
        human[0][0][0][2] = 100  # B
        human[0][0][0][5] = 50   # N
        baseline = SimpleNamespace(human_primary=human, vehicle_primary=[0, 0, 0, 0, 0])

        result = evaluate_p0(
            baseline,
            {'ir0': 0, 'ir1': 1, 'cmf0': 1, 'cmf1': 0.8, 'severity_only': True},
        )

        self.assertEqual(result['effective_cmf'], 0.8)
        self.assertAlmostEqual(result['ccc'][1][1][1][3], -20)
        self.assertAlmostEqual(result['ccc'][1][1][1][6], 20)
        self.assertAlmostEqual(result['pcc'][1][1][1][3], 80)
        self.assertAlmostEqual(result['pcc'][1][1][1][6], 70)

