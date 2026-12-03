from datetime import timedelta

from django.utils import timezone

from groups.models import Membership, MembershipStatus, RosanaRole
from notifications.models import Notification

from .entitlements import AccessState, subscription_access_state
from .models import AuditEvent, SubscriptionAcquisition, SubscriptionWarning


WARNING_DAYS = (90, 60, 30, 14, 7, 1)


def subscription_lifecycle_banner(subscription, now=None):
    """Return UI-safe lifecycle messaging without changing entitlement rules."""
    now = now or timezone.now()
    state = subscription_access_state(subscription, now)
    if subscription is None:
        return {'code': 'unlicensed', 'tone': 'warning', 'message': 'No active subscription is configured for this organization.'}
    if subscription.status == 'past_due':
        return {'code': 'payment_past_due', 'tone': 'warning', 'message': 'Payment processing needs attention. This is separate from ordinary subscription expiration.'}
    if subscription.ends_at and subscription.ends_at > now and state == AccessState.ACTIVE:
        days = max((subscription.ends_at.date() - now.date()).days, 0)
        if days <= 30:
            return {'code': 'renewal_due', 'tone': 'warning', 'days_remaining': days, 'message': f'This subscription ends in {days} day(s). Renew before the end date to avoid restricted access.'}
    messages = {
        AccessState.EXPIRED_GRACE: ('renewal_grace', 'This subscription is in its renewal grace period. Existing records remain viewable while renewal is resolved.'),
        AccessState.EXPIRED_RESTRICTED: ('renewal_restricted', 'This subscription is in a restricted period. Renew to restore changes and full access.'),
        AccessState.EXPIRED_LOCKED: ('renewal_locked', 'This organization is locked pending renewal. No deletion is performed automatically.'),
        AccessState.ARCHIVE_DUE: ('archive_due', 'This organization is eligible for archival review. Recovery and reporting must be completed before any deletion is considered.'),
    }
    code, message = messages.get(state, ('active', 'Subscription is active.'))
    return {'code': code, 'tone': 'warning' if code != 'active' else 'success', 'message': message}


def lifecycle_recipients(subscription):
    group = subscription.group
    user_ids = {group.admin_id}
    user_ids.update(Membership.objects.filter(
        group=group,
        status=MembershipStatus.GOOD_STANDING,
        is_financial_admin=True,
    ).values_list('user_id', flat=True))
    user_ids.update(Membership.objects.filter(
        group=group,
        status=MembershipStatus.GOOD_STANDING,
        is_technical_admin=True,
    ).values_list('user_id', flat=True))
    return sorted(user_ids)


def generate_subscription_warnings(*, now=None, apply=False):
    """Generate an idempotent warning report; only ``apply=True`` writes."""
    now = now or timezone.now()
    report = {'mode': 'apply' if apply else 'dry-run', 'warnings': [], 'notifications': [], 'summary': {}}
    from .models import UserSubscription
    for subscription in UserSubscription.objects.select_related('group').filter(ends_at__isnull=False):
        if subscription.status in {'canceled', 'expired', 'past_due'}:
            continue
        for days in WARNING_DAYS:
            scheduled_for = subscription.ends_at - timedelta(days=days)
            if scheduled_for > now:
                continue
            code = f'renewal_{days}'
            if SubscriptionWarning.objects.filter(subscription=subscription, warning_code=code).exists():
                continue
            recipient_ids = lifecycle_recipients(subscription)
            message = f'Subscription for {subscription.group.name} ends in approximately {days} day(s).'
            entry = {
                'subscription_id': subscription.pk,
                'group_id': subscription.group_id,
                'warning_code': code,
                'scheduled_for': scheduled_for,
                'recipient_ids': recipient_ids,
                'message': message,
            }
            report['warnings'].append(entry)
            if apply:
                warning = SubscriptionWarning.objects.create(
                    subscription=subscription, warning_code=code,
                    scheduled_for=scheduled_for, sent_at=now,
                    recipients=recipient_ids, message=message,
                )
                AuditEvent.objects.create(
                    action='subscription.lifecycle_warning_generated',
                    entity_type='SubscriptionWarning', entity_id=str(warning.pk),
                    group=subscription.group, after={'warning_code': code, 'recipient_ids': recipient_ids},
                )
                if subscription.acquisition_type == SubscriptionAcquisition.NEGOTIATED:
                    for user_id in recipient_ids:
                        notification, created = Notification.objects.get_or_create(
                            group=subscription.group, user_id=user_id,
                            notification_type=Notification.Type.SUBSCRIPTION_WARNING,
                            status=Notification.Status.PENDING,
                            defaults={'message': message},
                        )
                        if created:
                            report['notifications'].append({'notification_id': notification.pk, 'user_id': user_id})
    report['summary'] = {
        'warnings': len(report['warnings']),
        'notifications': len(report['notifications']),
    }
    return report
