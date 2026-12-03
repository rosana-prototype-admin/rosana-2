import json

from django.core.management.base import BaseCommand
from django.db import transaction

from accounts.entitlements import effective_product_roles, entitlement_context
from accounts.models import SubscriptionSeat, SubscriptionSeatType
from groups.models import Membership, RosanaRole
from groups.permissions import GROUP_PERMISSION_DEFINITIONS, effective_group_permissions, group_permission_entitlements


# This map is intentionally explicit. It is the compatibility contract for
# records created before product roles became independent flags.
LEGACY_ROLE_MAP = {
    RosanaRole.FINANCIAL_ADMIN: {
        'is_financial_admin': True,
        'is_technical_admin': False,
        'is_technical_user': False,
        'is_commenter': True,
    },
    RosanaRole.TECHNICAL_ADMIN: {
        'is_financial_admin': False,
        'is_technical_admin': True,
        'is_technical_user': False,
        'is_commenter': True,
    },
    RosanaRole.TECHNICAL_USER: {
        'is_financial_admin': False,
        'is_technical_admin': False,
        'is_technical_user': True,
        'is_commenter': True,
    },
    RosanaRole.COMMENTER: {
        'is_financial_admin': False,
        'is_technical_admin': False,
        'is_technical_user': False,
        'is_commenter': True,
    },
}


def _role_names(roles):
    return sorted(str(role) for role in roles)


class Command(BaseCommand):
    help = (
        'Report or migrate legacy group permissions into explicit product roles. '
        'Dry-run is the default; use --apply to write role flags and eligible seats.'
    )

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true', help='Apply safe role and seat changes.')
        parser.add_argument('--output', help='Write the JSON report to this file as well as stdout.')

    def handle(self, *args, **options):
        report = self.build_report(apply=options['apply'])
        rendered = json.dumps(report, indent=2, sort_keys=True, default=str)
        self.stdout.write(rendered)
        if options.get('output'):
            with open(options['output'], 'w', encoding='utf-8') as report_file:
                report_file.write(rendered)
                report_file.write('\n')

    def build_report(self, *, apply=False):
        report = {
            'mode': 'apply' if apply else 'dry-run',
            'migration_rules': {
                'legacy_role_map': LEGACY_ROLE_MAP,
                'group_permissions': 'preserved as delegated governance/billing/product assignments; never converted to product roles',
                'seat_rule': 'technical_admin receives technical_admin seat; technical_user receives technical_user seat when an active subscription has capacity',
            },
            'users_migrated': [],
            'roles_assigned': [],
            'seat_assignments_created': [],
            'conflicts_requiring_manual_review': [],
            'assigned_but_not_effective_permissions': [],
        }

        with transaction.atomic():
            for membership in Membership.objects.select_related('user', 'group').order_by('pk'):
                expected = LEGACY_ROLE_MAP[membership.rosana_role]
                current = {field: bool(getattr(membership, field)) for field in expected}
                explicit_roles = _role_names(effective_product_roles(membership))
                expected_roles = _role_names(
                    role for role, flags in LEGACY_ROLE_MAP.items()
                    if any(expected[field] and flags[field] for field in expected)
                )
                # The legacy role is authoritative only when no independent
                # product flags have been deliberately assigned yet.
                has_independent_assignment = any(current[field] for field in ('is_financial_admin', 'is_technical_admin', 'is_technical_user'))
                if not has_independent_assignment and current != expected:
                    report['roles_assigned'].append({
                        'membership_id': membership.pk,
                        'user_id': membership.user_id,
                        'username': membership.user.username,
                        'group_id': membership.group_id,
                        'legacy_role': membership.rosana_role,
                        'assigned_roles': [role for role, enabled in expected.items() if enabled],
                    })
                    if apply:
                        Membership.objects.filter(pk=membership.pk).update(**expected)
                        membership.refresh_from_db()
                elif has_independent_assignment and membership.rosana_role != RosanaRole.COMMENTER and explicit_roles != expected_roles:
                    report['conflicts_requiring_manual_review'].append({
                        'type': 'legacy_role_and_product_roles_disagree',
                        'membership_id': membership.pk,
                        'user_id': membership.user_id,
                        'group_id': membership.group_id,
                        'legacy_role': membership.rosana_role,
                        'product_roles': explicit_roles,
                    })

                report['users_migrated'].append({
                    'membership_id': membership.pk,
                    'user_id': membership.user_id,
                    'username': membership.user.username,
                    'group_id': membership.group_id,
                    'product_roles': _role_names(effective_product_roles(membership)),
                })

                context = entitlement_context(membership.user, membership.group)
                assigned = membership.permissions or {}
                effective = effective_group_permissions(membership.user, membership.group, assigned)
                entitlements = group_permission_entitlements(membership.group)
                for definition in GROUP_PERMISSION_DEFINITIONS:
                    code = definition['code']
                    if assigned.get(code) and not effective.get(code):
                        report['assigned_but_not_effective_permissions'].append({
                            'membership_id': membership.pk,
                            'user_id': membership.user_id,
                            'group_id': membership.group_id,
                            'permission': code,
                            'reason': 'plan entitlement unavailable' if entitlements.get(code) is False else 'role or subscription access does not currently allow it',
                            'access_state': context.access_state,
                        })

                technical_role = membership.is_technical_admin or membership.is_technical_user
                subscription = context.subscription
                if technical_role and subscription and context.access_state == 'active':
                    seat_type = SubscriptionSeatType.TECHNICAL_ADMIN if membership.is_technical_admin else SubscriptionSeatType.TECHNICAL_USER
                    active_seat = SubscriptionSeat.objects.filter(subscription=subscription, user=membership.user, released_at__isnull=True).first()
                    if active_seat is None:
                        has_capacity = SubscriptionSeat.objects.filter(subscription=subscription, released_at__isnull=True).count() < subscription.seat_limit
                        if has_capacity:
                            seat_data = {
                                'membership_id': membership.pk,
                                'user_id': membership.user_id,
                                'group_id': membership.group_id,
                                'subscription_id': subscription.pk,
                                'seat_type': seat_type,
                            }
                            report['seat_assignments_created'].append(seat_data)
                            if apply:
                                SubscriptionSeat.objects.create(subscription=subscription, user=membership.user, seat_type=seat_type)
                        else:
                            report['conflicts_requiring_manual_review'].append({
                                'type': 'seat_exhaustion',
                                'membership_id': membership.pk,
                                'user_id': membership.user_id,
                                'group_id': membership.group_id,
                                'subscription_id': subscription.pk,
                                'requested_seat_type': seat_type,
                            })
            if not apply:
                transaction.set_rollback(True)

        report['summary'] = {
            'users_migrated': len(report['users_migrated']),
            'roles_assigned': len(report['roles_assigned']),
            'seat_assignments_created': len(report['seat_assignments_created']),
            'conflicts_requiring_manual_review': len(report['conflicts_requiring_manual_review']),
            'assigned_but_not_effective_permissions': len(report['assigned_but_not_effective_permissions']),
        }
        return report
