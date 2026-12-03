import json

from django.core.management.base import BaseCommand

from accounts.lifecycle import generate_subscription_warnings


class Command(BaseCommand):
    help = 'Report or generate idempotent subscription renewal warnings.'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true', help='Persist warnings and enterprise notifications.')
        parser.add_argument('--output', help='Also write the JSON report to this path.')

    def handle(self, *args, **options):
        report = generate_subscription_warnings(apply=options['apply'])
        rendered = json.dumps(report, indent=2, default=str)
        self.stdout.write(rendered)
        if options.get('output'):
            with open(options['output'], 'w', encoding='utf-8') as report_file:
                report_file.write(rendered + '\n')
