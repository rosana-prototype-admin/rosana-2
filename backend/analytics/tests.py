from pathlib import Path
from types import SimpleNamespace

from django.core.exceptions import ValidationError
from django.core.management.base import CommandError
from django.test import SimpleTestCase, TestCase

from .management.commands.import_sample_analytics import Command, _parse_iowa_sheet

from .engine import (
    AnalyticsValidationError,
    HUMAN_PRIMARY_SHAPE,
    PREPARATION_SHAPE,
    REV1F_SHAPE,
    RUNTIME_SHAPE,
    cellwise,
    cohort,
    evaluate_cmf,
    from_preparation,
    migrate_rev1f,
    pack,
    to_preparation,
    validate_full,
)
from .services import evaluate_p0
from .models import BaselineCount, BaselineDataset
from geo.models import CountryCode


def empty_human():
    return [[[0 for _ in range(35)] for _ in range(6)] for _ in range(5)]


class CountContractTests(SimpleTestCase):
    def test_pack_rebuilds_rev1g_aggregates_and_vehicle_cells(self):
        human = empty_human()
        human[0][0][0] = 2
        human[1][5][6] = None
        full = pack(human, [1, 2, 3, 4, 5])

        self.assertEqual(full[1][1][1], 2)
        self.assertIsNone(full[2][6][7])
        self.assertEqual(full[1][7][0], 1)
        self.assertEqual(full[0][7][0], 15)
        self.assertEqual(full[0][1][1], 2)
        self.assertTrue(validate_full(full))

    def test_structural_vehicle_cells_must_be_zero(self):
        human = empty_human()
        full = pack(human, [0, 0, 0, 0, 0])
        full[1][7][1] = 1
        with self.assertRaises(AnalyticsValidationError):
            validate_full(full)

    def test_cellwise_preserves_null_and_applies_factors(self):
        human = empty_human()
        human[0][0][0] = 100
        human[0][5][0] = None
        result = cellwise(human, 0.4, 0.75)
        self.assertEqual(result[0][0][0], 30)
        self.assertIsNone(result[0][5][0])

    def test_cmf_functions_and_domains(self):
        self.assertEqual(evaluate_cmf([0, 0, 0.75], 'Q'), 0.75)
        self.assertAlmostEqual(evaluate_cmf([1, 1, 0], 'E', 0), 1)
        with self.assertRaises(AnalyticsValidationError):
            evaluate_cmf([1, 1, 0], 'L', 0)

    def test_p0_severity_only_reconstructs_n(self):
        human = empty_human()
        human[0][2][0] = 100  # B
        human[0][5][0] = 50   # N
        baseline = SimpleNamespace(human_primary=human, vehicle_primary=[0, 0, 0, 0, 0])

        result = evaluate_p0(
            baseline,
            {'ir0': 0, 'ir1': 1, 'cmf0': 1, 'cmf1': 0.8, 'severity_only': True},
        )

        self.assertEqual(result['effective_cmf'], 0.8)
        self.assertAlmostEqual(result['ccc'][1][3][1], -20)
        self.assertAlmostEqual(result['ccc'][1][6][1], 20)
        self.assertAlmostEqual(result['pcc'][1][3][1], 80)
        self.assertAlmostEqual(result['pcc'][1][6][1], 70)

    def test_preparation_round_trip(self):
        human = empty_human()
        human[0][0][cohort(5, 1) - 1] = 10
        human[0][5][cohort(5, 1) - 1] = None
        runtime = pack(human, [0, 0, 0, 0, 70])
        preparation = to_preparation(runtime)
        self.assertEqual((len(preparation), len(preparation[0]), len(preparation[0][0])), (6, 8, 48))
        self.assertEqual(from_preparation(preparation), runtime)

    def test_invalid_shapes_are_rejected(self):
        with self.assertRaises(AnalyticsValidationError):
            pack([[[0] * 35 for _ in range(6)] for _ in range(4)], [0] * 5)
        with self.assertRaises(AnalyticsValidationError):
            from_preparation([[[0] * 48 for _ in range(8)] for _ in range(5)])

    def test_revision_1f_transpose_requires_reconciled_marginals(self):
        old = [[[[0 for _ in range(8)] for _ in range(6)] for _ in range(8)] for _ in range(6)]
        old[1][1][1][1] = 3
        with self.assertRaises(AnalyticsValidationError):
            migrate_rev1f(old)

    def test_contract_constants(self):
        self.assertEqual(RUNTIME_SHAPE, (6, 8, 36))
        self.assertEqual(HUMAN_PRIMARY_SHAPE, (5, 6, 35))
        self.assertEqual(PREPARATION_SHAPE, (6, 8, 48))
        self.assertEqual(REV1F_SHAPE, (6, 8, 6, 8))


class IowaImportParserTests(SimpleTestCase):
    class Worksheet:
        title = 'City of Test'

        def __init__(self, rows):
            self.rows = rows

        def iter_rows(self, values_only=False):
            return iter(self.rows)

    def _worksheet(self):
        rows = [[None] * 51 for _ in range(72)]
        rows[0][1] = 'City of Test'
        rows[1][1] = 'US000000000'
        for mode, header in enumerate((2, 16, 30, 44, 58), start=1):
            rows[header][1] = f'{mode}: Mode {mode}'
            for level_index, level in enumerate(('K', 'A', 'B', 'C', 'U', 'N', 'V')):
                row = rows[header + 2 + level_index]
                row[3] = 35 if level in ('K', 'A', 'B', 'C') else (5 if level == 'V' else None)
                for age in range(7):
                    for gender in range(5):
                        row[10 + age * 6 + gender] = 1 if level in ('K', 'A', 'B', 'C') else None
        return self.Worksheet(rows)

    def test_parser_splits_human_cohorts_and_mode_vehicle_totals(self):
        record = _parse_iowa_sheet(self._worksheet())

        self.assertEqual((len(record['human_primary']), len(record['human_primary'][0]),
                          len(record['human_primary'][0][0])), (5, 6, 35))
        self.assertEqual(record['human_primary'][0][0][0], 1)
        self.assertEqual(record['vehicle_primary'], [5, 5, 5, 5, 5])
        self.assertIsNone(record['human_primary'][0][5][0])

    def test_parser_rejects_inconsistent_source_total(self):
        worksheet = self._worksheet()
        worksheet.rows[4][3] = 34

        with self.assertRaisesRegex(CommandError, 'does not match detail total'):
            _parse_iowa_sheet(worksheet)

    def test_parser_rejects_any_vehicle_demographic_detail(self):
        worksheet = self._worksheet()
        worksheet.rows[10][10] = 1

        with self.assertRaisesRegex(CommandError, 'V demographic cells'):
            _parse_iowa_sheet(worksheet)


class IowaImportPersistenceTests(TestCase):
    def test_import_persists_independent_cells_and_source_aggregates(self):
        parser = IowaImportParserTests()
        record = _parse_iowa_sheet(parser._worksheet())
        CountryCode.objects.get_or_create(
            alpha_2='US',
            defaults={
                'alpha_3': 'USA',
                'name_short': 'United States',
                'name_long': 'United States of America',
            },
        )

        Command()._import_baselines(
            [record],
            Path('sample.xlsx'),
            {
                'reference_start': '2016-01-01',
                'reference_end': '2025-12-31',
                'data_version': 1,
            },
        )

        baseline = BaselineDataset.objects.get(dataset_key='iowa-bcc-us000000000', version=1)
        self.assertEqual(baseline.count_contract, BaselineDataset.Contract.REV1G)
        self.assertEqual(baseline.human_primary[0][0][0], 1)
        self.assertEqual(baseline.counts.count(), 1055)
        self.assertEqual(baseline.source_aggregates.count(), 35)
        self.assertEqual(
            baseline.counts.get(mode=1, severity='K', age=1, gender=1).count,
            1,
        )
        self.assertEqual(
            baseline.counts.get(mode=1, severity='V', age=0, gender=0).count,
            5,
        )
        self.assertEqual(
            baseline.source_aggregates.get(mode=1, severity='K').count,
            35,
        )


class BaselineModelTests(TestCase):
    def setUp(self):
        self.baseline = BaselineDataset.objects.create(
            dataset_key='rev1g-test',
            version=1,
            scope=BaselineDataset.Scope.AREA,
            count_contract=BaselineDataset.Contract.REV1G,
        )

    def test_vehicle_rows_require_zero_age_and_gender(self):
        valid = BaselineCount(
            baseline=self.baseline,
            mode=1,
            severity=BaselineCount.Severity.V,
            age=0,
            gender=0,
            count=2,
        )
        valid.full_clean()

        invalid = BaselineCount(
            baseline=self.baseline,
            mode=1,
            severity=BaselineCount.Severity.V,
            age=1,
            gender=1,
            count=2,
        )
        with self.assertRaises(ValidationError):
            invalid.full_clean()

    def test_validated_baseline_is_immutable(self):
        self.baseline.status = BaselineDataset.Status.VALIDATED
        self.baseline.save()
        self.baseline.source_name = 'changed'
        with self.assertRaises(ValidationError):
            self.baseline.save()
