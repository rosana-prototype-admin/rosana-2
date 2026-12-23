from pathlib import Path
from types import SimpleNamespace

from django.core.exceptions import ValidationError
from django.core.management.base import CommandError
from django.test import SimpleTestCase, TestCase
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from .management.commands.import_sample_analytics import Command, _parse_iowa_sheet
from .acceptance import HELMET_ACCEPTANCE_FIXTURE, run_helmet_acceptance_fixture
from cmfs.models import CMF, CMFCoefficient, CMFMetadata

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
from .services import (
    _baseline_primary,
    calculate_economic_summary,
    compare_scenario_runs,
    evaluate_p0,
    validate_baseline,
    validate_strategy_inputs,
)
from .models import BaselineCount, BaselineDataset, BaselineSourceAggregate
from geo.models import CountryCode
from accounts.models import Plan, PlanFeature, User, UserSubscription
from focusareas.models import FocusArea, InterventionType
from groups.models import Group
from projects.models import Opportunity, Project, Site, Strategy


def empty_human():
    return [[[0 for _ in range(35)] for _ in range(6)] for _ in range(5)]


class CountContractTests(SimpleTestCase):
    def test_economic_summary_reports_nominal_lifecycle_cost_without_fake_valuation(self):
        def runtime(value):
            output = [[[None for _ in range(36)] for _ in range(8)] for _ in range(6)]
            for mode in range(1, 6):
                for severity in range(1, 7):
                    for cohort_index in range(1, 36):
                        output[mode][severity][cohort_index] = value
                output[mode][7][0] = value
            return output

        summary = calculate_economic_summary(
            {
                'project_cost': 1000,
                'installation_cost': 500,
                'maintenance_cost': 100,
                'service_life': 5,
            },
            runtime(2),
            runtime(1),
        )

        self.assertEqual(summary['lifecycle_cost'], 2000)
        self.assertEqual(summary['avoided_human_total'], 1050)
        self.assertEqual(summary['avoided_vehicle_total'], 5)
        self.assertAlmostEqual(summary['cost_per_avoided_human'], 2000 / 1050)
        self.assertEqual(summary['benefit_valuation'], 'not_supplied')
        self.assertEqual(summary['discounting'], 'not_applied')

    def test_compare_scenario_runs_aggregates_severity_totals(self):
        def runtime(human_value, vehicle_value):
            output = [[[None for _ in range(36)] for _ in range(8)] for _ in range(6)]
            for mode in range(1, 6):
                for severity in range(1, 7):
                    for cohort_index in range(1, 36):
                        output[mode][severity][cohort_index] = human_value
                output[mode][7][0] = vehicle_value
            return output

        first = SimpleNamespace(
            pk=11, baseline_id=3, strategy_id=4, strategy=SimpleNamespace(__str__=lambda self: 'Strategy A'),
            status='completed', outputs={'bcc': runtime(2, 4), 'pcc': runtime(1, 3)},
            calculation_fingerprint='a', calculation_snapshot={}, inputs={}, warnings=[], created_at=None,
        )
        second = SimpleNamespace(
            pk=12, baseline_id=3, strategy_id=5, strategy=SimpleNamespace(__str__=lambda self: 'Strategy B'),
            status='completed', outputs={'bcc': runtime(2, 4), 'pcc': runtime(0.5, 2)},
            calculation_fingerprint='b', calculation_snapshot={}, inputs={}, warnings=[], created_at=None,
        )

        report = compare_scenario_runs([first, second])

        self.assertEqual(report['run_count'], 2)
        self.assertEqual(report['comparisons'][0]['totals']['K']['baseline'], 350)
        self.assertEqual(report['comparisons'][0]['totals']['K']['avoided'], 175)
        self.assertEqual(report['comparisons'][0]['totals']['V']['baseline'], 20)
        self.assertEqual(report['comparisons'][1]['totals']['K']['reduction_rate'], 0.75)

    def test_strategy_parameter_metadata_enforces_required_and_declared_inputs(self):
        cmf = SimpleNamespace(
            metadata=SimpleNamespace(parameter_metadata=[{
                'key': 'ti0', 'label': 'Existing intensity', 'type': 'number',
                'required': True, 'minimum': 0,
            }]),
            coefficients=SimpleNamespace(all=lambda: []),
        )
        strategy = SimpleNamespace(intervention_type=SimpleNamespace(cmf=cmf))
        with self.assertRaisesRegex(AnalyticsValidationError, 'Missing required Strategy input: ti0'):
            validate_strategy_inputs(strategy, {'use_catalog_cmf': True})
        with self.assertRaisesRegex(AnalyticsValidationError, 'outside its declared bounds'):
            validate_strategy_inputs(strategy, {'use_catalog_cmf': True, 'ti0': -1})
        with self.assertRaisesRegex(AnalyticsValidationError, 'Undeclared Strategy inputs'):
            validate_strategy_inputs(strategy, {'use_catalog_cmf': True, 'ti0': 1, 'speed': 30})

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

    def test_p0_uses_strategy_catalog_cmf_by_mode_and_severity(self):
        class CoefficientManager:
            def __init__(self, rows):
                self.rows = rows

            def all(self):
                return self.rows

        rows = [
            SimpleNamespace(
                travel_mode=mode,
                severity=severity,
                coefficient_a=0,
                coefficient_b=0,
                coefficient_c=0.5 if severity != 'V' else 0.75,
            )
            for mode in range(1, 6)
            for severity in ('K', 'A', 'B', 'C', 'U', 'N', 'V')
        ]
        cmf = SimpleNamespace(
            code='cmf-test-catalog',
            title='Catalog test CMF',
            metadata=SimpleNamespace(cmf_math='Q'),
            coefficients=CoefficientManager(rows),
        )
        strategy = SimpleNamespace(intervention_type=SimpleNamespace(cmf=cmf))
        human = empty_human()
        human[0][2][0] = 100
        baseline = SimpleNamespace(human_primary=human, vehicle_primary=[70, 0, 0, 0, 0])

        result = evaluate_p0(
            baseline,
            {'ir0': 0, 'ir1': 1, 'human_af': 1, 'vehicle_af': 1},
            strategy=strategy,
        )

        self.assertEqual(result['cmf_source'], 'catalog')
        self.assertEqual(result['cmf_title'], 'Catalog test CMF')
        self.assertEqual(result['effective_cmf'][0][2], 0.5)
        self.assertAlmostEqual(result['ccc'][1][3][1], -50)
        self.assertAlmostEqual(result['vehicle_effective_cmf'][0], 0.75)
        self.assertAlmostEqual(result['ccc'][1][7][0], -17.5)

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


class AcceptanceFixtureTests(SimpleTestCase):
    def test_documented_helmet_example_matches_expected_outputs(self):
        result = run_helmet_acceptance_fixture()
        expected = HELMET_ACCEPTANCE_FIXTURE['expected']
        tolerance = HELMET_ACCEPTANCE_FIXTURE['tolerance']

        actual = {
            'bcc': result['bcc_human_primary'][1][2][0],
            'acc': result['acc_human_primary'][1][2][0],
            'ccc': result['ccc_human_primary'][1][2][0],
            'pcc': result['pcc_human_primary'][1][2][0],
            'f0': result['f0'][1][2],
            'f1': result['f1'][1][2],
            'effective_cmf': result['effective_cmf'][1][2],
        }
        for key, value in expected.items():
            self.assertAlmostEqual(actual[key], value, delta=tolerance)

        self.assertEqual(result['cmf_source'], 'catalog')
        self.assertAlmostEqual(result['ccc_human_primary'][1][5][0], 10.0, delta=tolerance)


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

    def test_parser_accepts_current_iowa_aggregate_row_layout(self):
        rows = [[None] * 51 for _ in range(72)]
        rows[0][1] = 'State of Iowa'
        rows[1][1] = 'US1900000000'
        for mode, header in enumerate((2, 16, 30, 44, 58), start=1):
            rows[header][1] = f'{mode}: Mode {mode}'
            rows[header + 1][1] = 'Annualized (2016-25)'
            rows[header + 2][1] = 'KABCU'
            for level_index, level in enumerate(('K', 'A', 'B', 'C', 'U', 'N', 'V'), start=3):
                row = rows[header + level_index]
                row[1] = f'{level}: {level}'
                row[3] = 35 if level in ('K', 'A', 'B', 'C') else (5 if level == 'V' else None)
                for age in range(7):
                    for gender in range(5):
                        row[10 + age * 6 + gender] = 1 if level in ('K', 'A', 'B', 'C') else None

        record = _parse_iowa_sheet(self.Worksheet(rows))

        self.assertEqual(record['human_primary'][0][0][0], 1)
        self.assertEqual(record['vehicle_primary'], [5, 5, 5, 5, 5])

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

    def test_count_rows_are_authoritative_over_json_primary_fields(self):
        human = empty_human()
        human[0][0][0] = 999
        self.baseline.human_primary = human
        self.baseline.vehicle_primary = [0, 0, 0, 0, 0]
        self.baseline.save()
        BaselineCount.objects.create(
            baseline=self.baseline,
            mode=1,
            severity=BaselineCount.Severity.K,
            age=1,
            gender=1,
            count=2,
        )

        primary, _ = _baseline_primary(self.baseline)

        self.assertEqual(primary[0][0][0], 2)

    def test_validation_reports_required_and_optional_unavailable_cells(self):
        BaselineCount.objects.create(
            baseline=self.baseline,
            mode=1,
            severity=BaselineCount.Severity.K,
            age=1,
            gender=1,
            count=2,
        )
        BaselineCount.objects.create(
            baseline=self.baseline,
            mode=1,
            severity=BaselineCount.Severity.U,
            age=1,
            gender=1,
            count=None,
            status=BaselineCount.Status.UNAVAILABLE,
        )
        BaselineCount.objects.create(
            baseline=self.baseline,
            mode=1,
            severity=BaselineCount.Severity.V,
            age=0,
            gender=0,
            count=None,
            status=BaselineCount.Status.UNAVAILABLE,
        )

        report = validate_baseline(self.baseline)

        self.assertEqual(report['status'], 'incomplete')
        self.assertEqual(report['required_cells']['total'], 700)
        self.assertEqual(report['required_cells']['available'], 1)
        self.assertEqual(report['unavailable_by_severity']['U'], 175)
        self.assertEqual(report['unavailable_by_severity']['V'], 5)

    def test_validation_distinguishes_known_zero_from_unavailable_n_cells(self):
        BaselineCount.objects.create(
            baseline=self.baseline, mode=1, severity='N', age=1, gender=1, count=0,
        )
        BaselineCount.objects.create(
            baseline=self.baseline, mode=1, severity='N', age=1, gender=2, count=None,
            status=BaselineCount.Status.UNAVAILABLE,
        )

        report = validate_baseline(self.baseline)

        self.assertEqual(report['n_v']['N']['status'], 'partial')
        self.assertEqual(report['n_v']['N']['available'], 1)
        self.assertEqual(report['n_v']['N']['known_zero'], 1)
        self.assertEqual(report['n_v']['N']['unavailable'], 174)

    def test_validation_reports_vehicle_source_total_without_fake_allocation(self):
        for mode in range(1, 6):
            BaselineSourceAggregate.objects.create(
                baseline=self.baseline, mode=mode, severity='V', count=10 * mode,
                units='vehicles',
            )

        report = validate_baseline(self.baseline)

        self.assertEqual(report['n_v']['V']['status'], 'source_total_only')
        self.assertEqual(report['n_v']['V']['source_total'], 150)
        self.assertEqual(report['n_v']['V']['allocated_total'], 0)
        self.assertIsNone(report['n_v']['V']['allocation_difference'])
        self.assertIn('mode level', report['n_v_warnings'][0])

    def test_validation_reconciles_complete_vehicle_allocation(self):
        for mode in range(1, 6):
            BaselineCount.objects.create(
                baseline=self.baseline, mode=mode, severity='V', age=0, gender=0,
                count=mode,
            )
            BaselineSourceAggregate.objects.create(
                baseline=self.baseline, mode=mode, severity='V', count=mode,
                units='vehicles',
            )

        report = validate_baseline(self.baseline)

        self.assertEqual(report['n_v']['V']['status'], 'complete')
        self.assertEqual(report['n_v']['V']['source_total'], 15)
        self.assertEqual(report['n_v']['V']['allocated_total'], 15)
        self.assertEqual(report['n_v']['V']['allocation_difference'], 0)


class BaselineApiTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username='analytics-platform-admin',
            email='analytics-platform-admin@example.com',
            password='pw',
            is_staff=True,
        )
        focus_area = FocusArea.objects.get(name='Vulnerable Road Users')
        lead_agency = Group.objects.create(name='Analytics Lead Agency', admin=self.user)
        opportunity = Opportunity.objects.create(
            title='Analytics Opportunity',
            focus_area=focus_area,
            lead_agency=lead_agency,
            manager=self.user,
        )
        project = Project.objects.create(opportunity=opportunity, title='Analytics Project')
        self.site = Site.objects.create(project=project, title='Analytics Site')
        human = empty_human()
        human[0][0][0] = 999
        self.baseline = BaselineDataset.objects.create(
            dataset_key='api-rev1g',
            version=1,
            scope=BaselineDataset.Scope.SITE,
            site=self.site,
            count_contract=BaselineDataset.Contract.REV1G,
            human_primary=human,
            vehicle_primary=[0, 0, 0, 0, 0],
        )
        BaselineCount.objects.create(
            baseline=self.baseline,
            mode=1,
            severity=BaselineCount.Severity.K,
            age=1,
            gender=1,
            count=2,
        )
        BaselineSourceAggregate.objects.create(
            baseline=self.baseline,
            mode=1,
            severity=BaselineCount.Severity.K,
            count=2,
            units='persons',
        )
        self.client.force_authenticate(user=self.user)

    def test_baseline_detail_exposes_cells_aggregates_and_validation(self):
        response = self.client.get(f'/api/baselines/{self.baseline.pk}/')

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data['counts']), 1)
        self.assertEqual(len(response.data['source_aggregates']), 1)
        self.assertEqual(response.data['counts'][0]['count'], 2.0)
        self.assertEqual(response.data['human_primary'][0][0][0], 2.0)
        self.assertEqual(response.data['validation']['status'], 'incomplete')

    def test_validation_endpoint_returns_same_report(self):
        response = self.client.get(f'/api/baselines/{self.baseline.pk}/validation/')

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['contract'], BaselineDataset.Contract.REV1G)
        self.assertEqual(response.data['source_aggregates']['total'], 1)
        self.assertEqual(response.data['required_cells']['missing'], 699)

    def test_scenario_endpoint_uses_strategy_catalog_cmf(self):
        plan = Plan.objects.create(code='analytics-test', name='Analytics test plan')
        PlanFeature.objects.create(plan=plan, feature_code='analyze', enabled=True)
        UserSubscription.objects.create(
            group=self.baseline.site.get_opportunity().lead_agency,
            plan=plan,
            plan_code='basic',
            starts_at=timezone.now(),
        )
        cmf = CMF.objects.create(
            code='cmf-api-catalog',
            title='API Catalog CMF',
            is_builtin=True,
        )
        metadata = CMFMetadata.objects.get(cmf=cmf)
        metadata.cmf_group1 = 'Test'
        metadata.cmf_math = CMFMetadata.Math.QUADRATIC
        metadata.applicability_factors = [[0.5] * 7 for _ in range(5)]
        metadata.save(update_fields=['cmf_group1', 'cmf_math', 'applicability_factors'])
        CMFCoefficient.objects.bulk_create([
            CMFCoefficient(
                cmf=cmf,
                travel_mode=mode,
                severity=severity,
                coefficient_c=0.5 if severity != 'V' else 0.75,
            )
            for mode in range(1, 6)
            for severity in ('K', 'A', 'B', 'C', 'U', 'N', 'V')
        ])
        intervention_type = InterventionType.objects.create(name='API Catalog Intervention', cmf=cmf)
        strategy = Strategy.objects.create(site=self.site, intervention_type=intervention_type)

        response = self.client.post(
            f'/api/sites/{self.site.pk}/scenarios/',
            {
                'baseline': self.baseline.pk,
                'strategy': strategy.pk,
                'inputs': {
                    'ir0': 0, 'ir1': 1, 'human_af': 1, 'vehicle_af': 1,
                    'use_catalog_applicability': True,
                },
            },
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertEqual(response.data['engine_version'], 'p0-2')
        self.assertEqual(response.data['outputs']['cmf_source'], 'catalog')
        self.assertEqual(response.data['outputs']['cmf_title'], 'API Catalog CMF')
        self.assertEqual(response.data['outputs']['applicability_source'], 'catalog')
        self.assertEqual(response.data['outputs']['acc_human_primary'][0][0][0], 1.0)
        self.assertEqual(len(response.data['calculation_fingerprint']), 64)
        self.assertEqual(response.data['reproducibility']['status'], 'current')

        sensitivity = self.client.post(
            f"/api/scenarios/{response.data['id']}/sensitivity/",
            {'parameters': {'ir1': [0.5, 1.0]}},
            format='json',
        )

        self.assertEqual(sensitivity.status_code, status.HTTP_200_OK, sensitivity.data)
        self.assertEqual(sensitivity.data['method'], 'one_at_a_time')
        self.assertEqual(len(sensitivity.data['cases']), 2)
        self.assertEqual(sensitivity.data['cases'][0]['parameter'], 'ir1')
        self.assertIn('economic', sensitivity.data['cases'][0])

        uncertainty = self.client.post(
            f"/api/scenarios/{response.data['id']}/uncertainty/",
            {'parameters': {'ir1': {'low': 0.5, 'high': 1.0}}},
            format='json',
        )

        self.assertEqual(uncertainty.status_code, status.HTTP_200_OK, uncertainty.data)
        self.assertEqual(uncertainty.data['method'], 'endpoint_interval')
        self.assertEqual(uncertainty.data['probability_model'], 'not_supplied')
        self.assertEqual(uncertainty.data['cases'][0]['bounds']['low'], 0.5)
        self.assertIn('low', uncertainty.data['cases'][0]['outcomes']['K']['avoided'])

        self.baseline.source_name = 'updated after run'
        self.baseline.save(update_fields=['source_name', 'modified_at'])
        detail = self.client.get(f"/api/scenarios/{response.data['id']}/")

        self.assertEqual(detail.status_code, status.HTTP_200_OK)
        self.assertEqual(detail.data['reproducibility']['status'], 'stale')
        self.assertIn('baseline', detail.data['reproducibility']['changed_components'])
