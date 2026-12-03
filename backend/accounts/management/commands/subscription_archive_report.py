import json

from django.core.management.base import BaseCommand
from django.utils import timezone

from accounts.entitlements import AccessState, subscription_access_state
from accounts.models import UserSubscription


class Command(BaseCommand):
    help = 'Produce a non-destructive archive/recovery report; never deletes data.'

    def add_arguments(self, parser):
        parser.add_argument('--output', help='Also write the JSON report to this path.')

    def handle(self, *args, **options):
        now = timezone.now()
        rows = []
        for subscription in UserSubscription.objects.select_related('group').all():
            state = subscription_access_state(subscription, now)
            if state != AccessState.ARCHIVE_DUE:
                continue
            rows.append({
                'subscription_id': subscription.pk,
                'group_id': subscription.group_id,
                'group_name': subscription.group.name,
                'state': state,
                'subscription_status': subscription.status,
                'ends_at': subscription.ends_at,
                'member_count': subscription.group.effective_members().count(),
                'active_seat_count': subscription.seats.filter(released_at__isnull=True).count(),
                'recovery_required_before_deletion': True,
            })
        report = {'generated_at': now, 'deletion_performed': False, 'archive_due': rows, 'count': len(rows)}
        rendered = json.dumps(report, indent=2, default=str)
        self.stdout.write(rendered)
        if options.get('output'):
            with open(options['output'], 'w', encoding='utf-8') as report_file:
                report_file.write(rendered + '\n')
