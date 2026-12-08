from datetime import timedelta

from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from groups.models import Group, Membership, RosanaRole

from .models import Plan, PlanFeature, SubscriptionSeat, User, UserSubscription


class OrganizationSubscriptionWorkflowTests(APITestCase):
    def setUp(self):
        self.technical_admin = User.objects.create_user(
            username='technical-admin', email='technical-admin@example.com', password='pw'
        )
        self.financial_admin = User.objects.create_user(
            username='financial-admin', email='financial-admin@example.com', password='pw'
        )
        self.commenter = User.objects.create_user(
            username='commenter', email='commenter@example.com', password='pw'
        )
        self.technical_user = User.objects.create_user(
            username='technical-user', email='technical-user@example.com', password='pw'
        )
        self.organization = Group.objects.create(name='Billing Organization', admin=self.technical_admin)
        Membership.objects.create(
            group=self.organization,
            user=self.financial_admin,
            rosana_role=RosanaRole.FINANCIAL_ADMIN,
        )
        Membership.objects.create(
            group=self.organization,
            user=self.commenter,
            rosana_role=RosanaRole.COMMENTER,
        )
        Membership.objects.create(
            group=self.organization,
            user=self.technical_user,
            rosana_role=RosanaRole.TECHNICAL_USER,
        )
        self.plan = Plan.objects.create(code='self-service-test', name='Self-Service Test')
        self.new_plan = Plan.objects.create(code='self-service-plus', name='Self-Service Plus')
        PlanFeature.objects.create(plan=self.plan, feature_code='manage_billing')
        self.subscription = UserSubscription.objects.create(
            group=self.organization,
            plan=self.plan,
            plan_code=self.plan.code,
            starts_at=timezone.now() - timedelta(days=1),
            seat_limit=3,
        )

    def url(self):
        return reverse('organization-subscription', args=[self.organization.pk])

    def users_url(self):
        return reverse('organization-subscription-users', args=[self.organization.pk])

    def seats_url(self):
        return reverse('organization-subscription-seat-list', args=[self.organization.pk])

    def seat_url(self, seat_id):
        return reverse('organization-subscription-seat-detail', args=[self.organization.pk, seat_id])

    def test_financial_and_technical_admins_can_view_billing_summary(self):
        for user in (self.financial_admin, self.technical_admin):
            self.client.force_authenticate(user=user)
            response = self.client.get(self.url())
            self.assertEqual(response.status_code, status.HTTP_200_OK)
            self.assertEqual(response.data['subscription']['plan_code'], self.plan.code)
            self.assertEqual(response.data['payment_processing'], 'not_configured')

    def test_platform_superuser_can_view_any_organization_subscription(self):
        platform_admin = User.objects.create_superuser(
            username='platform-admin',
            email='platform-admin@example.com',
            password='pw',
        )
        other_organization = Group.objects.create(
            name='Other Organization',
            admin=self.commenter,
        )
        other_subscription = UserSubscription.objects.create(
            group=other_organization,
            plan=self.plan,
            plan_code=self.plan.code,
            starts_at=timezone.now(),
            seat_limit=5,
        )

        self.client.force_authenticate(user=platform_admin)
        response = self.client.get(
            reverse('organization-subscription', args=[other_organization.pk])
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['subscription']['id'], other_subscription.pk)
        self.assertTrue(response.data['can_view_billing'])

    def test_platform_superuser_entitlement_display_uses_subscription_lifecycle(self):
        platform_admin = User.objects.create_superuser(
            username='entitlement-platform-admin',
            email='entitlement-platform-admin@example.com',
            password='pw',
        )
        self.subscription.ends_at = timezone.now() + timedelta(days=5)
        self.subscription.save(update_fields=['ends_at'])

        self.client.force_authenticate(user=platform_admin)
        response = self.client.get(reverse('my-entitlements'))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        record = next(item for item in response.data['entitlements'] if item['group_id'] == self.organization.pk)
        self.assertEqual(record['access_state'], 'active')
        self.assertEqual(record['organization_id'], self.organization.pk)
        self.assertTrue(record['is_platform_admin'])
        self.assertEqual(record['features']['analyze'], False)

    def test_commenter_can_view_basic_subscription_summary(self):
        self.client.force_authenticate(user=self.commenter)
        response = self.client.get(self.url())
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['subscription']['plan_code'], self.plan.code)
        self.assertFalse(response.data['can_view_billing'])
        self.assertFalse(response.data['can_change_subscription'])

    def test_financial_admin_can_simulate_plan_change(self):
        self.client.force_authenticate(user=self.financial_admin)
        response = self.client.patch(self.url(), {'plan_id': self.new_plan.pk}, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.subscription.refresh_from_db()
        self.assertEqual(self.subscription.plan_id, self.new_plan.pk)
        self.assertEqual(self.subscription.plan_code, self.new_plan.code)

    def test_technical_admin_can_view_but_not_change_subscription(self):
        self.client.force_authenticate(user=self.technical_admin)
        response = self.client.patch(self.url(), {'seat_limit': 20}, format='json')
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_billing_user_list_includes_active_seat_assignment(self):
        SubscriptionSeat.objects.create(
            subscription=self.subscription,
            user=self.technical_admin,
            seat_type='technical_admin',
        )
        self.client.force_authenticate(user=self.financial_admin)
        response = self.client.get(self.users_url())
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        by_username = {entry['username']: entry for entry in response.data['users']}
        self.assertEqual(by_username['technical-admin']['seat_type'], 'technical_admin')

    def test_technical_admin_can_assign_and_release_seat(self):
        self.client.force_authenticate(user=self.technical_admin)
        response = self.client.post(self.seats_url(), {'user_id': self.technical_user.pk}, format='json')
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        seat_id = response.data['id']
        self.assertEqual(response.data['user']['id'], self.technical_user.pk)

        response = self.client.get(self.users_url())
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        technical_user = next(entry for entry in response.data['users'] if entry['id'] == self.technical_user.pk)
        self.assertEqual(technical_user['seat_id'], seat_id)

        response = self.client.delete(self.seat_url(seat_id))
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)

    def test_financial_admin_cannot_assign_seats(self):
        self.client.force_authenticate(user=self.financial_admin)
        response = self.client.post(self.seats_url(), {'user_id': self.commenter.pk}, format='json')
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_seat_assignment_respects_subscription_limit(self):
        self.subscription.seat_limit = 1
        self.subscription.save(update_fields=['seat_limit'])
        self.client.force_authenticate(user=self.technical_admin)
        response = self.client.post(self.seats_url(), {'user_id': self.technical_user.pk}, format='json')
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        response = self.client.post(self.seats_url(), {'user_id': self.technical_user.pk}, format='json')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_technical_user_can_self_register_when_plan_allows_it(self):
        self.subscription.plan.technical_user_seat_policy = 'self_registration'
        self.subscription.plan.save(update_fields=['technical_user_seat_policy'])
        self.client.force_authenticate(user=self.technical_user)
        response = self.client.post(self.seats_url(), {'user_id': self.technical_user.pk}, format='json')
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data['seat_type'], 'technical_user')

    def test_technical_user_cannot_self_register_without_policy_support(self):
        self.client.force_authenticate(user=self.technical_user)
        response = self.client.post(self.seats_url(), {'user_id': self.technical_user.pk}, format='json')
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
