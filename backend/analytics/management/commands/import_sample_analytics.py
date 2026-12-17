"""Import the supplied Iowa BCC workbook and motorcycle-helmet CMF matrix."""

import math
import re
from datetime import date
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from analytics.engine import (
    HUMAN_PRIMARY_SHAPE,
    LEGACY_COMBINED_PRIMARY_SHAPE,
    _validate_primary,
    validate_legacy_combined,
)
from analytics.models import BaselineCount, BaselineDataset, BaselineSourceAggregate
from cmfs.models import CMF, CMFCoefficient, CMFMetadata
from geo.models import CountryCode, Jcode


MODE_NAMES = (
    'MV Occupants',
    'Motorcyclists',
    'Bicyclists',
    'Pedestrians',
    'Other Road Users',
)
LEVELS = ('K', 'A', 'B', 'C', 'U', 'N', 'V')
GENDER_NAMES = ('Boys & Men', 'Girls & Women', 'Non-Binary', 'Unspecified', 'Unknown')
CMF_CODE = 'cmf-motorcycle-helmets'


def _nested(shape, value=None):
    if not shape:
        return value
    return [_nested(shape[1:], value) for _ in range(shape[0])]


def _number(value, *, label):
    if value is None or value == '':
        return None
    try:
        result = float(value)
    except (TypeError, ValueError) as exc:
        raise CommandError(f'{label} must be numeric; got {value!r}.') from exc
    if not math.isfinite(result) or result < 0:
        raise CommandError(f'{label} must be a finite non-negative number; got {value!r}.')
    return result


def _mode_rows(rows):
    blocks = {}
    for index, row in enumerate(rows):
        label = row[1] if len(row) > 1 else None
        match = re.match(r'^(\d+):\s*(.+)$', str(label or ''))
        if match and int(match.group(1)) in range(1, 6):
            blocks[int(match.group(1))] = index
    missing = [mode for mode in range(1, 6) if mode not in blocks]
    if missing:
        raise CommandError(f'Workbook is missing mode blocks: {missing}.')
    return blocks


def _level_rows(rows, header_index, sheet_title):
    """Find exact severity rows in both supplied Iowa sheet layouts.

    The current workbook includes an aggregate KABCU row before K/A/B/C/U/N/V;
    the earlier sample layout starts directly at the first severity row.  Scan
    labels instead of relying on a fixed offset so both remain importable.
    """
    result = {}
    for row_index in range(header_index + 1, len(rows)):
        label = str(rows[row_index][1] if len(rows[row_index]) > 1 else '').strip()
        if re.match(r'^\d+:\s*', label):
            break
        match = re.match(r'^([KAB CUNV]):\s*', label)
        if match:
            result[match.group(1).replace(' ', '')] = row_index
        if len(result) == len(LEVELS):
            break
    if not result:
        # Preserve compatibility with the compact fixture layout used by the
        # original parser tests, which omits severity labels.
        result = {level: header_index + 2 + index for index, level in enumerate(LEVELS)}
    missing = [level for level in LEVELS if level not in result]
    if missing:
        raise CommandError(
            f'Sheet {sheet_title!r} is missing severity rows: {", ".join(missing)}.'
        )
    return result


def _parse_iowa_sheet(ws):
    rows = [list(row) for row in ws.iter_rows(values_only=True)]
    if len(rows) < 72 or len(rows[1]) < 51:
        raise CommandError(f'Sheet {ws.title!r} does not match the Iowa sample layout.')
    jcode = str(rows[1][1]).strip()
    title = str(rows[0][1]).strip()
    if not jcode.startswith('US'):
        raise CommandError(f'Sheet {ws.title!r} has invalid J-Code {jcode!r}.')

    legacy_primary = _nested(LEGACY_COMBINED_PRIMARY_SHAPE)
    human_primary = _nested(HUMAN_PRIMARY_SHAPE)
    vehicle_primary = [None for _ in range(5)]
    source_totals = {}
    blocks = _mode_rows(rows)
    for mode, header_index in blocks.items():
        source_totals[mode] = {}
        level_rows = _level_rows(rows, header_index, ws.title)
        for level_index, level in enumerate(LEVELS):
            row = rows[level_rows[level]]
            source_totals[mode][level] = _number(row[3], label=f'{ws.title} mode {mode} {level} total')
            for age in range(7):
                for gender in range(5):
                    column = 10 + age * 6 + gender
                    value = _number(
                        row[column],
                        label=f'{ws.title} mode {mode} age {age} gender {gender} level {level}',
                    )
                    if level in ('K', 'A', 'B', 'C') and value is None:
                        raise CommandError(
                            f'{ws.title} has a missing required {level} value '
                            f'for mode {mode}, age {age}, gender {gender}.'
                        )
                    legacy_primary[mode - 1][age][gender][level_index] = value
                    if level != 'V':
                        human_primary[mode - 1][level_index][age * 5 + gender] = value

            # The workbook supplies a V total but no V age/gender breakdown.
            # Keep a known zero as zero; otherwise preserve the missing detail.
            if level == 'V':
                v_detail = [
                    legacy_primary[mode - 1][age][gender][level_index]
                    for age in range(7)
                    for gender in range(5)
                ]
                if any(value not in (None, 0) for value in v_detail):
                    raise CommandError(
                        f'{ws.title} has V demographic cells, but Rev1G requires vehicle counts '
                        'to be stored separately at age=0 and gender=0.'
                    )
                else:
                    vehicle_primary[mode - 1] = source_totals[mode][level]

            if level != 'V':
                detail_values = [
                    human_primary[mode - 1][level_index][age * 5 + gender]
                    for age in range(7)
                    for gender in range(5)
                ]
                total = source_totals[mode][level]
                if total is not None and all(value is not None for value in detail_values):
                    detail_total = sum(detail_values)
                    if not math.isclose(detail_total, total, rel_tol=1e-9, abs_tol=1e-9):
                        raise CommandError(
                            f'{ws.title} mode {mode} {level} source total {total} '
                            f'does not match detail total {detail_total}.'
                        )

    try:
        validate_legacy_combined(legacy_primary)
        _validate_primary(human_primary, vehicle_primary)
    except ValueError as exc:
        raise CommandError(f'Sheet {ws.title!r} failed primary-array validation: {exc}') from exc

    return {
        'jcode': jcode,
        'title': title,
        'primary_counts': legacy_primary,
        'human_primary': human_primary,
        'vehicle_primary': vehicle_primary,
        'source_totals': source_totals,
        'sheet': ws.title,
    }


def _safe_formula(value):
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value or '').strip()
    if text.startswith('='):
        match = re.fullmatch(r'=\s*([0-9.]+)\s*([+-])\s*([0-9.]+)\s*', text)
        if not match:
            raise CommandError(f'Unsupported CMF formula {text!r}; enter its numeric result.')
        left, operator, right = float(match.group(1)), match.group(2), float(match.group(3))
        return left + right if operator == '+' else left - right
    return _number(value, label='CMF coefficient')


def _parse_cmf_workbook(path):
    try:
        from openpyxl import load_workbook
    except ImportError as exc:
        raise CommandError('openpyxl is required to import Excel workbooks.') from exc

    workbook = load_workbook(path, data_only=False, read_only=True)
    if not workbook.worksheets:
        raise CommandError('The CMF workbook has no worksheets.')
    rows = [list(row) for row in workbook.worksheets[0].iter_rows(values_only=True)]
    coefficients = []
    comments = []
    for index, row in enumerate(rows):
        label = str(row[1] or '') if len(row) > 1 else ''
        match = re.match(r'^(\d+):\s*(.+)$', label)
        if not match:
            continue
        mode = int(match.group(1))
        if mode not in range(1, 6):
            continue
        for offset, level in enumerate(LEVELS, start=1):
            source = rows[index + offset]
            coefficients.append({
                'travel_mode': mode,
                'severity': level,
                'coefficient_a': _safe_formula(source[2]),
                'coefficient_b': _safe_formula(source[3]),
                'coefficient_c': _safe_formula(source[4]),
            })
        if len(row) > 6 and row[6]:
            comments.append(str(row[6]).strip())

    expected = {(mode, level) for mode in range(1, 6) for level in LEVELS}
    actual = {(item['travel_mode'], item['severity']) for item in coefficients}
    if len(coefficients) != 35 or actual != expected:
        raise CommandError('The CMF workbook must contain exactly 35 KABCUNV coefficient cells.')
    return {'coefficients': coefficients, 'comments': comments}


class Command(BaseCommand):
    help = 'Import annualized Iowa BCC sample data and the motorcycle-helmet CMF matrix.'

    def add_arguments(self, parser):
        parser.add_argument('--casualty-workbook', type=Path)
        parser.add_argument('--cmf-workbook', type=Path)
        parser.add_argument('--data-version', type=int, default=1)
        parser.add_argument('--reference-start', default='2016-01-01')
        parser.add_argument('--reference-end', default='2025-12-31')
        parser.add_argument('--dry-run', action='store_true')

    def handle(self, *args, **options):
        casualty_path = options.get('casualty_workbook')
        cmf_path = options.get('cmf_workbook')
        if not casualty_path and not cmf_path:
            raise CommandError('Provide --casualty-workbook and/or --cmf-workbook.')

        casualty_records = []
        if casualty_path:
            if not casualty_path.exists():
                raise CommandError(f'Casualty workbook not found: {casualty_path}')
            try:
                from openpyxl import load_workbook
            except ImportError as exc:
                raise CommandError('openpyxl is required to import Excel workbooks.') from exc
            workbook = load_workbook(casualty_path, data_only=True, read_only=True)
            casualty_records = [_parse_iowa_sheet(ws) for ws in workbook.worksheets]

        cmf_record = None
        if cmf_path:
            if not cmf_path.exists():
                raise CommandError(f'CMF workbook not found: {cmf_path}')
            cmf_record = _parse_cmf_workbook(cmf_path)

        if options['dry_run']:
            self.stdout.write(self.style.WARNING('Dry run; no database records were changed.'))
            self.stdout.write(f'BCC sheets: {len(casualty_records)}')
            self.stdout.write(f'CMF cells: {len(cmf_record["coefficients"]) if cmf_record else 0}')
            return

        with transaction.atomic():
            if casualty_records:
                self._import_baselines(casualty_records, casualty_path, options)
            if cmf_record:
                self._import_cmf(cmf_record, cmf_path)

        self.stdout.write(self.style.SUCCESS(
            f'Imported {len(casualty_records)} area baseline(s)'
            f'{" and the motorcycle-helmet CMF" if cmf_record else ""}.'
        ))

    def _import_baselines(self, records, path, options):
        try:
            reference_start = date.fromisoformat(options['reference_start'])
            reference_end = date.fromisoformat(options['reference_end'])
        except ValueError as exc:
            raise CommandError('Reference dates must use YYYY-MM-DD.') from exc
        country = CountryCode.objects.get(alpha_2='US')
        for record in records:
            jcode, _ = Jcode.objects.update_or_create(
                id=record['jcode'],
                defaults={
                    'country_code': country,
                    'state': 'Iowa',
                    'county': '',
                    'place_name_short': record['title'].replace('State of ', '').replace('City of ', ''),
                    'place_name_long': record['title'],
                    'census_place_name': record['title'],
                },
            )
            dataset_key = f'iowa-bcc-{record["jcode"].lower()}'
            defaults = {
                'scope': BaselineDataset.Scope.AREA,
                'jcode': jcode,
                'reference_start': reference_start,
                'reference_end': reference_end,
                'source_type': 'sample_workbook',
                'source_name': path.name,
                'source_version': '2016-2025 annualized',
                'estimation_method': 'Annualized values supplied by workbook; no additional conversion.',
                'count_contract': BaselineDataset.Contract.REV1G,
                'primary_counts': record['primary_counts'],
                'human_primary': record['human_primary'],
                'vehicle_primary': [
                    record['vehicle_primary'][mode] for mode in range(5)
                ],
                'provenance': {
                    'source_file': path.name,
                    'source_sheet': record['sheet'],
                    'source_format': 'Iowa_Sample_Data2a annualized demographic matrix',
                    'annualized_in_source': True,
                    'severity_levels': list(LEVELS),
                    'source_aggregate_totals': record['source_totals'],
                    'v_allocation': 'null_when_only_mode_total_is_supplied',
                },
                'completeness': {
                    'array_shape': list(HUMAN_PRIMARY_SHAPE),
                    'required_levels': ['K', 'A', 'B', 'C'],
                    'optional_levels': ['U', 'N', 'V'],
                    'v_demographic_detail': False,
                },
                'status': BaselineDataset.Status.DRAFT,
                'is_current': True,
            }
            baseline, created = BaselineDataset.objects.get_or_create(
                dataset_key=dataset_key,
                version=options['data_version'],
                defaults=defaults,
            )
            if not created:
                if baseline.status == BaselineDataset.Status.VALIDATED:
                    raise CommandError(
                        f'{dataset_key} v{options["data_version"]} is validated; import as a new version.'
                    )
                for field, value in defaults.items():
                    setattr(baseline, field, value)
                baseline.save()

            BaselineCount.objects.filter(baseline=baseline).delete()
            BaselineSourceAggregate.objects.filter(baseline=baseline).delete()
            BaselineCount.objects.bulk_create([
                BaselineCount(
                    baseline=baseline,
                    mode=mode,
                    severity=severity,
                    age=age,
                    gender=gender,
                    count=record['human_primary'][mode - 1][level_index][(age - 1) * 5 + (gender - 1)],
                    status=(
                        BaselineCount.Status.UNAVAILABLE
                        if record['human_primary'][mode - 1][level_index][(age - 1) * 5 + (gender - 1)] is None
                        else BaselineCount.Status.OBSERVED
                    ),
                    units='persons',
                    provenance={
                        'source_file': path.name,
                        'source_sheet': record['sheet'],
                        'source_format': 'Iowa_Sample_Data2a annualized demographic matrix',
                    },
                )
                for mode in range(1, 6)
                for level_index, severity in enumerate(('K', 'A', 'B', 'C', 'U', 'N'))
                for age in range(1, 8)
                for gender in range(1, 6)
            ] + [
                BaselineCount(
                    baseline=baseline,
                    mode=mode,
                    severity='V',
                    age=0,
                    gender=0,
                    count=record['vehicle_primary'][mode - 1],
                    status=(
                        BaselineCount.Status.UNAVAILABLE
                        if record['vehicle_primary'][mode - 1] is None
                        else BaselineCount.Status.OBSERVED
                    ),
                    units='vehicles',
                    provenance={
                        'source_file': path.name,
                        'source_sheet': record['sheet'],
                        'source_format': 'Iowa_Sample_Data2a mode-level vehicle total',
                    },
                )
                for mode in range(1, 6)
            ])
            BaselineSourceAggregate.objects.bulk_create([
                BaselineSourceAggregate(
                    baseline=baseline,
                    mode=mode,
                    severity=severity,
                    age=0,
                    gender=0,
                    count=record['source_totals'][mode][severity],
                    units='vehicles' if severity == 'V' else 'persons',
                    is_independent=True,
                    provenance={
                        'source_file': path.name,
                        'source_sheet': record['sheet'],
                        'source_field': 'mode total',
                    },
                )
                for mode in range(1, 6)
                for severity in LEVELS
            ])

    def _import_cmf(self, record, path):
        cmf, _ = CMF.objects.update_or_create(
            code=CMF_CODE,
            defaults={
                'title': 'Motorcycle Helmet Use (vs. No Helmet)',
                'is_builtin': True,
                'author_id': None,
                'permission_scope': CMF.PermissionScope.GLOBAL,
                'cmf_source': path.name,
            },
        )
        CMFMetadata.objects.update_or_create(
            cmf=cmf,
            defaults={
                'cmf_group1': 'Powersport Vehicle Users --> Motorcycles',
                'cmf_group2': None,
                'cmf_group3': None,
                'cmf_math': CMFMetadata.Math.QUADRATIC,
                'mod_code1': 'RFALL',
                'mod_code2': 'VTALL',
                'mod_code3': 'MCALL',
                'mod_code4': 'CCNON',
                'mod_code5': 'IXALL',
                'age_0004': 1.0,
                'age_0509': 1.0,
                'age_1014': 1.0,
                'age_1519': 1.0,
                'age_2064': 1.0,
                'age_65up': 1.0,
                'descr_en_us': 'Imported from the supplied motorcycle-helmet matrix. ' + ' '.join(record['comments']),
            },
        )
        CMFCoefficient.objects.filter(cmf=cmf).delete()
        CMFCoefficient.objects.bulk_create([
            CMFCoefficient(cmf=cmf, **coefficient)
            for coefficient in record['coefficients']
        ])
