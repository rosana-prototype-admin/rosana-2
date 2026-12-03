from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from focusareas.models import FocusArea
from groups.models import Group, Membership, MembershipStatus, RosanaRole
from groups.permissions import effective_group_permissions
from projects.permissions import can_comment, can_read, can_write
from projects.models import Opportunity, ResourceReviewAccess

from .entitlements import (
    AccessState,
    can_use_feature,
    can_view_billing,
    can_view_existing,
    entitlement_context,
    subscription_access_state,
)
from .models import Plan, PlanFeature, SubscriptionSeat, User, UserSubscription


class AuthorizationMatrixTests(TestCase):
    """Cross-domain authorization regression matrix for the Phase 10 rollout."""

    def setUp(self):
        self.admin = User.objects.create_user(username='matrix-admin', email='matrix-admin@example.com', password='pw')
        self.staff = User.objects.create_user(username='matrix-staff', email='matrix-staff@example.com', password='pw', is_staff=True)
        self.inactive_staff = User.objects.create_user(username='matrix-inactive-staff', email='matrix-inactive@example.com', password='pw', is_staff=True, is_active=False)
        self.technical_admin = User.objects.create_user(username='matrix-technical-admin', email='matrix-ta@example.com', password='pw')
        self.technical_user = User.objects.create_user(username='matrix-technical-user', email='matrix-tu@example.com', password='pw')
        self.financial_admin = User.objects.create_user(username='matrix-financial-admin', email='matrix-fa@example.com', password='pw')
        self.commenter = User.objects.create_user(username='matrix-commenter', email='matrix-commenter@example.com', password='pw')
        self.reviewer = User.objects.create_user(username='matrix-reviewer', email='matrix-reviewer@example.com', password='pw')
        self.organization = Group.objects.create(name='Matrix organization', admin=self.admin)
        self.child = Group.objects.create(name='Matrix child', parent=self.organization, admin=self.admin)
        Membership.objects.create(group=self.organization, user=self.technical_admin, is_technical_admin=True)
        Membership.objects.create(group=self.organization, user=self.technical_user, is_technical_user=True)
        Membership.objects.create(group=self.organization, user=self.financial_admin, is_financial_admin=True)
        Membership.objects.create(group=self.organization, user=self.commenter, is_commenter=True)
        self.plan = Plan.objects.create(code='matrix-plan', name='Matrix plan')
        for code in ('analyze', 'comment', 'view_existing', 'manage_billing', 'manage_users', 'delete_resources'):
            PlanFeature.objects.create(plan=self.plan, feature_code=code, enabled=True)
        self.subscription = UserSubscription.objects.create(
            group=self.organization, plan=self.plan, plan_code=self.plan.code,
            starts_at=timezone.now() - timedelta(days=1), seat_limit=1,
        )
        SubscriptionSeat.objects.create(subscription=self.subscription, user=self.technical_user)
        self.focus_area = FocusArea.objects.get(name='Vulnerable Road Users')
        self.opportunity = Opportunity.objects.create(
            title='Matrix opportunity', focus_area=self.focus_area,
            lead_agency=self.organization, manager=self.admin,
        )

    def test_subscription_lifecycle_matrix(self):
        cases = [
            ('active', None, AccessState.ACTIVE),
            ('past_due', None, AccessState.EXPIRED_GRACE),
            ('paused', None, AccessState.EXPIRED_RESTRICTED),
            ('canceled', timezone.now() - timedelta(days=100), AccessState.EXPIRED_RESTRICTED),
            ('canceled', timezone.now() - timedelta(days=220), AccessState.EXPIRED_LOCKED),
            ('canceled', timezone.now() - timedelta(days=400), AccessState.ARCHIVE_DUE),
        ]
        for status, ends_at, expected in cases:
            with self.subTest(status=status, ends_at=ends_at):
                self.subscription.status = status
                self.subscription.ends_at = ends_at
                self.assertEqual(subscription_access_state(self.subscription), expected)

    def test_product_role_matrix_and_combined_roles(self):
        expected = {
            self.technical_admin: ('manage_billing', 'analyze'),
            self.technical_user: ('analyze', 'comment'),
            self.financial_admin: ('manage_billing', 'view_existing'),
            self.commenter: ('comment', 'view_existing'),
        }
        for user, (allowed, also_allowed) in expected.items():
            with self.subTest(user=user.username):
                self.assertTrue(can_use_feature(user, allowed, self.organization))
                self.assertTrue(can_use_feature(user, also_allowed, self.organization))
        combined = Membership.objects.get(group=self.organization, user=self.financial_admin)
        combined.is_technical_admin = True
        combined.save(update_fields=['is_technical_admin', 'is_commenter'])
        self.assertTrue(can_use_feature(self.financial_admin, 'analyze', self.organization))
        self.assertTrue(can_view_billing(self.financial_admin, self.organization))

    def test_group_admin_and_delegated_permission_matrix(self):
        self.assertTrue(can_use_feature(self.admin, 'analyze', self.organization))
        delegated = Membership.objects.get(group=self.organization, user=self.technical_user)
        delegated.permissions = {'create_modify_opportunity': True}
        delegated.save(update_fields=['permissions'])
        self.assertTrue(effective_group_permissions(self.technical_user, self.organization, delegated.permissions)['create_modify_opportunity'])
        self.plan.features.filter(feature_code='analyze').update(enabled=False)
        self.assertFalse(effective_group_permissions(self.technical_user, self.organization, delegated.permissions)['create_modify_opportunity'])

    def test_child_group_uses_parent_subscription_but_not_unrelated_membership(self):
        child_member = User.objects.create_user(username='child-member', email='child@example.com', password='pw')
        Membership.objects.create(group=self.child, user=child_member, is_commenter=True)
        self.assertEqual(entitlement_context(child_member, self.child).subscription, self.subscription)
        self.assertEqual(entitlement_context(child_member, self.child).access_state, AccessState.ACTIVE)
        self.assertTrue(can_use_feature(self.commenter, 'comment', self.child))

    def test_platform_admin_requires_active_staff_and_is_read_only_for_domain_changes(self):
        self.assertTrue(can_view_existing(self.staff, self.organization))
        self.assertEqual(entitlement_context(self.inactive_staff, self.organization).access_state, AccessState.UNLICENSED)
        self.assertFalse(can_view_billing(self.inactive_staff, self.organization))
        self.assertFalse(can_use_feature(self.inactive_staff, 'analyze', self.organization))

    def test_seat_exhaustion_and_release_matrix(self):
        second_user = User.objects.create_user(username='second-tech', email='second-tech@example.com', password='pw')
        Membership.objects.create(group=self.organization, user=second_user, is_technical_user=True)
        self.assertFalse(can_use_feature(second_user, 'analyze', self.organization))
        SubscriptionSeat.objects.filter(subscription=self.subscription, user=self.technical_user).update(released_at=timezone.now())
        self.assertFalse(can_use_feature(self.technical_user, 'analyze', self.organization))
        SubscriptionSeat.objects.create(subscription=self.subscription, user=second_user)
        self.assertTrue(can_use_feature(second_user, 'analyze', self.organization))

    def test_external_review_access_is_independent_of_membership_and_owner_lifecycle(self):
        ResourceReviewAccess.objects.create(
            resource=self.opportunity, invited_user=self.reviewer, created_by=self.admin,
            permission=ResourceReviewAccess.Permission.COMMENT,
        )
        self.assertTrue(can_read(self.reviewer, self.opportunity))
        self.assertTrue(can_comment(self.reviewer, self.opportunity))
        self.assertFalse(can_write(self.reviewer, self.opportunity))
        self.assertFalse(Membership.objects.filter(group=self.organization, user=self.reviewer).exists())
        self.subscription.status = 'paused'
        self.subscription.save(update_fields=['status'])
        self.assertTrue(can_read(self.reviewer, self.opportunity))

    def test_non_good_standing_product_role_is_not_effective(self):
        membership = Membership.objects.get(group=self.organization, user=self.technical_user)
        membership.status = MembershipStatus.ARCHIVED
        membership.save(update_fields=['status'])
        self.assertFalse(can_use_feature(self.technical_user, 'analyze', self.organization))
