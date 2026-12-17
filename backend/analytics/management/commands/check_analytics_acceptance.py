"""Run the documented Rev1G end-to-end acceptance fixture."""

from django.core.management.base import BaseCommand, CommandError

from analytics.acceptance import HELMET_ACCEPTANCE_FIXTURE, run_helmet_acceptance_fixture


class Command(BaseCommand):
    help = 'Run the documented Rev1G motorcycle-helmet acceptance fixture.'

    def handle(self, *args, **options):
        result = run_helmet_acceptance_fixture()
        tolerance = HELMET_ACCEPTANCE_FIXTURE['tolerance']
        expected = HELMET_ACCEPTANCE_FIXTURE['expected']
        actual = {
            'bcc': result['bcc_human_primary'][1][2][0],
            'acc': result['acc_human_primary'][1][2][0],
            'ccc': result['ccc_human_primary'][1][2][0],
            'pcc': result['pcc_human_primary'][1][2][0],
            'f0': result['f0'][1][2],
            'f1': result['f1'][1][2],
            'effective_cmf': result['effective_cmf'][1][2],
        }
        failures = [
            f'{key}: expected {expected[key]!r}, got {actual[key]!r}'
            for key in expected
            if abs(actual[key] - expected[key]) > tolerance
        ]
        if failures:
            raise CommandError('Acceptance fixture failed: ' + '; '.join(failures))
        self.stdout.write(self.style.SUCCESS(
            f"Acceptance fixture {HELMET_ACCEPTANCE_FIXTURE['id']} passed "
            f'(tolerance {tolerance:g}).'
        ))
        self.stdout.write(
            f"BCC={actual['bcc']:.3f} ACC={actual['acc']:.3f} "
            f"CCC={actual['ccc']:.3f} PCC={actual['pcc']:.3f}"
        )
