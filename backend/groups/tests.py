from django.db import IntegrityError, transaction
from django.core.exceptions import ValidationError
from io import StringIO
import json
from datetime import timedelta

from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from accounts.models import AuditEvent, Plan, PlanFeature, User, UserSubscription
from geo.models import Jcode

from .models import Group, Membership, RosanaRole
from .permissions import has_group_permission


class GroupsTestCase(APITestCase):
    def setUp(self):
        self.admin = User.objects.create_user(username='admin', email='admin@example.com', password='pw')
        self.other = User.objects.create_user(username='other', email='other@example.com', password='pw')

    def members_url(self, group):
        return f'/api/groups/{group.pk}/members/'

    def member_detail_url(self, group, user):
        return f'/api/groups/{group.pk}/members/{user.pk}/'

    def set_admin_url(self, group):
        return f'/api/groups/{group.pk}/set-admin/'


class GroupCrudTests(GroupsTestCase):
    def test_groups_have_explicit_billing_organization(self):
        organization = Group.objects.create(name='Organization', admin=self.admin)
        child = Group.objects.create(name='Department', parent=organization, admin=self.admin)

        organization.refresh_from_db()
        child.refresh_from_db()
        self.assertEqual(organization.billing_organization_id, organization.pk)
        self.assertEqual(child.billing_organization_id, organization.pk)
        self.assertTrue(organization.is_billing_organization)
        self.assertFalse(child.is_billing_organization)

    def test_reparenting_updates_explicit_billing_organization(self):
        first = Group.objects.create(name='First organization', admin=self.admin)
        second = Group.objects.create(name='Second organization', admin=self.other)
        child = Group.objects.create(name='Department', parent=first, admin=self.admin)

        child.parent = second
        child.save()
        child.refresh_from_db()

        self.assertEqual(child.billing_organization_id, second.pk)

    def test_subscription_cannot_be_attached_to_a_child_group(self):
        organization = Group.objects.create(name='Organization', admin=self.admin)
        child = Group.objects.create(name='Department', parent=organization, admin=self.admin)
        subscription = UserSubscription(
            group=child,
            plan_code='basic',
            starts_at=timezone.now(),
        )

        with self.assertRaises(ValidationError):
            subscription.full_clean()

    def test_mine_lists_only_groups_the_user_belongs_to_with_role(self):
        admin_group = Group.objects.create(name='Admin group', admin=self.admin)
        member_group = Group.objects.create(name='Member group', admin=self.other)
        Group.objects.create(name='Unrelated group', admin=self.other)
        Membership.objects.create(user=self.admin, group=member_group)

        self.client.force_authenticate(user=self.admin)
        response = self.client.get('/api/groups/mine/')

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            {group['name']: group['user_role'] for group in response.data},
            {'Admin group': 'admin', 'Member group': 'member'},
        )

    def test_platform_admin_can_list_all_groups(self):
        Group.objects.create(name='Admin group', admin=self.admin)
        member_group = Group.objects.create(name='Member group', admin=self.other)
        Membership.objects.create(user=self.admin, group=member_group)
        Group.objects.create(name='Unrelated group', admin=self.other)
        self.admin.is_staff = True
        self.admin.save(update_fields=['is_staff'])
        self.client.force_authenticate(user=self.admin)
        response = self.client.get('/api/groups/mine/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual({group['name'] for group in response.data}, {'Admin group', 'Member group', 'Unrelated group'})

    def test_platform_admin_can_view_unrelated_group_without_becoming_a_member(self):
        group = Group.objects.create(name='Unrelated group', admin=self.other)
        self.admin.is_staff = True
        self.admin.save(update_fields=['is_staff'])
        self.client.force_authenticate(user=self.admin)

        detail_response = self.client.get(f'/api/groups/{group.pk}/')
        members_response = self.client.get(self.members_url(group))

        self.assertEqual(detail_response.status_code, status.HTTP_200_OK)
        self.assertEqual(members_response.status_code, status.HTTP_200_OK)
        self.assertFalse(Membership.objects.filter(user=self.admin, group=group).exists())
        self.assertNotIn(self.admin.pk, [member['id'] for member in members_response.data])

    def test_platform_admin_can_delete_group(self):
        group = Group.objects.create(name='Imported group', admin=self.other)
        self.admin.is_staff = True
        self.admin.save(update_fields=['is_staff'])
        self.client.force_authenticate(user=self.admin)
        response = self.client.delete(f'/api/groups/{group.pk}/')
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)

    def test_admin_can_replace_group_jcodes(self):
        group = Group.objects.create(name='Agency', admin=self.admin)
        first = Jcode.objects.create(id='0400100', state='Arizona', county='Maricopa', place_name_short='Phoenix', place_name_long='Phoenix city')
        second = Jcode.objects.create(id='0600100', state='California', county='Los Angeles', place_name_short='LA', place_name_long='Los Angeles city')
        group.jcodes.add(first)

        self.client.force_authenticate(user=self.admin)
        response = self.client.patch(
            f'/api/groups/{group.pk}/jcodes/', {'jcode_ids': [second.pk]}, format='json'
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(list(group.jcodes.values_list('id', flat=True)), ['0600100'])
        self.assertEqual([jcode['id'] for jcode in response.data['jcodes']], ['0600100'])

    def test_non_admin_cannot_replace_group_jcodes(self):
        group = Group.objects.create(name='Agency', admin=self.other)
        jcode = Jcode.objects.create(id='0400100', state='Arizona', county='Maricopa', place_name_short='Phoenix', place_name_long='Phoenix city')

        self.client.force_authenticate(user=self.admin)
        response = self.client.patch(
            f'/api/groups/{group.pk}/jcodes/', {'jcode_ids': [jcode.pk]}, format='json'
        )

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_creator_becomes_admin_on_create(self):
        self.client.force_authenticate(user=self.admin)
        response = self.client.post('/api/groups/', {'name': 'Acme DOT'})
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data['name'], 'Acme DOT')
        self.assertIsNone(response.data['parent'])
        self.assertEqual(response.data['admin']['id'], self.admin.pk)
        # effective_members (the transitive "members" field) counts the
        # admin too -- they're a real member of their own group, just not
        # via a Membership row.
        self.assertEqual([m['id'] for m in response.data['members']], [self.admin.pk])

    def test_admin_can_create_subgroup_and_becomes_its_admin(self):
        parent = Group.objects.create(name='Acme DOT', admin=self.admin)
        self.client.force_authenticate(user=self.admin)
        response = self.client.post('/api/groups/', {'name': 'Traffic Engineering', 'parent': parent.pk})
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data['parent'], parent.pk)
        self.assertEqual(response.data['admin']['id'], self.admin.pk)

    def test_non_admin_cannot_create_subgroup(self):
        parent = Group.objects.create(name='Acme DOT', admin=self.other)
        self.client.force_authenticate(user=self.admin)
        response = self.client.post('/api/groups/', {'name': 'Traffic Engineering', 'parent': parent.pk})
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_name_unique_per_parent_not_globally(self):
        parent_a = Group.objects.create(name='Org A', admin=self.admin)
        parent_b = Group.objects.create(name='Org B', admin=self.admin)
        Group.objects.create(name='Finance', parent=parent_a, admin=self.admin)

        self.client.force_authenticate(user=self.admin)
        # Same name under a different parent is fine.
        response = self.client.post('/api/groups/', {'name': 'Finance', 'parent': parent_b.pk})
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

        # Same name under the same parent is rejected.
        response = self.client.post('/api/groups/', {'name': 'Finance', 'parent': parent_a.pk})
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_search_groups_by_name(self):
        Group.objects.create(name='City of Raleigh DOT', admin=self.admin)
        Group.objects.create(name='NCDOT', admin=self.admin)
        self.client.force_authenticate(user=self.admin)
        response = self.client.get('/api/groups/', {'q': 'raleigh'})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]['name'], 'City of Raleigh DOT')

    def test_group_discovery_does_not_expose_admin_or_member_profiles(self):
        self.admin.first_name = 'Admin'
        self.admin.last_name = 'Person'
        self.admin.save(update_fields=['first_name', 'last_name'])
        group = Group.objects.create(name='Discoverable group', admin=self.admin)
        Membership.objects.create(user=self.other, group=group)

        self.client.force_authenticate(user=self.other)
        response = self.client.get('/api/groups/', {'q': 'Discoverable'})

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data, [{
            'id': group.pk,
            'name': 'Discoverable group',
            'admin_display_name': 'Admin Person',
        }])

    def test_unrelated_group_detail_uses_discovery_serializer(self):
        group = Group.objects.create(name='Unrelated group', admin=self.other)
        Membership.objects.create(user=self.admin, group=group)

        stranger = User.objects.create_user(username='stranger', email='stranger@example.com', password='pw')
        self.client.force_authenticate(user=stranger)
        response = self.client.get(f'/api/groups/{group.pk}/')

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(set(response.data), {'id', 'name', 'admin_display_name'})
        self.assertNotIn('members', response.data)
        self.assertIsNone(response.data['admin_display_name'])

    def test_unrelated_user_cannot_list_group_members(self):
        group = Group.objects.create(name='Private group', admin=self.other)
        stranger = User.objects.create_user(username='stranger', email='stranger@example.com', password='pw')
        self.client.force_authenticate(user=stranger)

        response = self.client.get(self.members_url(group))

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_group_member_can_list_group_members(self):
        group = Group.objects.create(name='Member group', admin=self.other)
        Membership.objects.create(user=self.admin, group=group)
        self.client.force_authenticate(user=self.admin)

        response = self.client.get(self.members_url(group))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual({member['id'] for member in response.data}, {self.admin.pk, self.other.pk})

    def test_inactive_platform_admin_cannot_list_group_members(self):
        group = Group.objects.create(name='Private group', admin=self.other)
        self.admin.is_staff = True
        self.admin.is_active = False
        self.admin.save(update_fields=['is_staff', 'is_active'])
        self.client.force_authenticate(user=self.admin)

        response = self.client.get(self.members_url(group))

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_deleting_group_archives_group_and_subgroups(self):
        parent = Group.objects.create(name='Parent', admin=self.admin)
        child = Group.objects.create(name='Child', parent=parent, admin=self.admin)

        self.client.force_authenticate(user=self.admin)
        response = self.client.delete(f'/api/groups/{parent.pk}/')
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        parent.refresh_from_db()
        child.refresh_from_db()
        self.assertIsNotNone(parent.archived_at)
        self.assertIsNotNone(child.archived_at)

        response = self.client.get('/api/groups/mine/')
        self.assertEqual(response.data, [])

    def test_platform_admin_can_restore_archived_group_tree(self):
        parent = Group.objects.create(name='Parent', admin=self.other)
        child = Group.objects.create(name='Child', parent=parent, admin=self.other)
        parent.archived_at = timezone.now()
        parent.archived_by = self.other
        parent.save(update_fields=['archived_at', 'archived_by'])
        child.archived_at = parent.archived_at
        child.archived_by = self.other
        child.save(update_fields=['archived_at', 'archived_by'])

        self.admin.is_staff = True
        self.admin.save(update_fields=['is_staff'])
        self.client.force_authenticate(user=self.admin)
        response = self.client.post(f'/api/groups/{parent.pk}/restore/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        parent.refresh_from_db()
        child.refresh_from_db()
        self.assertIsNone(parent.archived_at)
        self.assertIsNone(child.archived_at)

    def test_non_admin_cannot_update_group(self):
        group = Group.objects.create(name='Parent', admin=self.other)
        self.client.force_authenticate(user=self.admin)
        response = self.client.patch(f'/api/groups/{group.pk}/', {'name': 'Hacked'})
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_non_admin_cannot_delete_group(self):
        group = Group.objects.create(name='Parent', admin=self.other)
        self.client.force_authenticate(user=self.admin)
        response = self.client.delete(f'/api/groups/{group.pk}/')
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_admin_can_update_group(self):
        group = Group.objects.create(name='Parent', admin=self.admin)
        self.client.force_authenticate(user=self.admin)
        response = self.client.patch(f'/api/groups/{group.pk}/', {'name': 'Renamed'})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['name'], 'Renamed')

    def test_member_with_organization_permission_can_rename_group(self):
        group = Group.objects.create(name='Parent', admin=self.admin)
        Membership.objects.create(
            user=self.other,
            group=group,
            permissions={'change_organization_name': True},
        )
        self.client.force_authenticate(user=self.other)
        response = self.client.patch(f'/api/groups/{group.pk}/', {'name': 'Renamed'})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['name'], 'Renamed')

    def test_member_without_organization_permission_cannot_rename_group(self):
        group = Group.objects.create(name='Parent', admin=self.admin)
        Membership.objects.create(user=self.other, group=group)
        self.client.force_authenticate(user=self.other)
        response = self.client.patch(f'/api/groups/{group.pk}/', {'name': 'Hacked'})
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)


class ExistingPermissionMigrationTests(GroupsTestCase):
    def test_dry_run_reports_explicit_role_mapping_without_writing(self):
        membership = Membership.objects.create(
            user=self.other,
            group=Group.objects.create(name='Migration group', admin=self.admin),
            rosana_role=RosanaRole.TECHNICAL_USER,
            is_technical_user=False,
            is_commenter=False,
        )
        Membership.objects.filter(pk=membership.pk).update(is_technical_user=False, is_commenter=False)
        membership.refresh_from_db()

        output = StringIO()
        from django.core.management import call_command
        call_command('migrate_existing_permissions', stdout=output)

        report = json.loads(output.getvalue())
        self.assertEqual(report['mode'], 'dry-run')
        self.assertGreaterEqual(report['summary']['roles_assigned'], 1)
        membership.refresh_from_db()
        self.assertFalse(membership.is_technical_user)

    def test_apply_assigns_roles_from_legacy_role(self):
        membership = Membership.objects.create(
            user=self.other,
            group=Group.objects.create(name='Apply group', admin=self.admin),
            rosana_role=RosanaRole.FINANCIAL_ADMIN,
            is_financial_admin=False,
            is_commenter=False,
        )
        Membership.objects.filter(pk=membership.pk).update(is_financial_admin=False, is_commenter=False)

        output = StringIO()
        from django.core.management import call_command
        call_command('migrate_existing_permissions', '--apply', stdout=output)

        membership.refresh_from_db()
        self.assertTrue(membership.is_financial_admin)
        self.assertTrue(membership.is_commenter)


class SubscribedGroupEntitlementTests(GroupsTestCase):
    def setUp(self):
        super().setUp()
        self.group = Group.objects.create(name='Subscribed Agency', admin=self.admin)
        self.plan = Plan.objects.create(code='group-test', name='Group Test Plan')
        for feature in ('manage_users', 'manage_groups'):
            PlanFeature.objects.create(plan=self.plan, feature_code=feature)
        self.subscription = UserSubscription.objects.create(
            group=self.group,
            plan=self.plan,
            plan_code='group-test',
            starts_at=timezone.now() - timedelta(days=1),
        )

    def test_delegated_permission_does_not_upgrade_commenter_to_user_admin(self):
        Membership.objects.create(
            user=self.other,
            group=self.group,
            permissions={'add_new_user': True},
        )
        target = User.objects.create_user(username='target', email='target@example.com', password='pw')
        self.client.force_authenticate(user=self.other)
        response = self.client.post(
            f'/api/groups/{self.group.pk}/invite/', {'user_id': target.pk}, format='json'
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_member_response_distinguishes_assigned_and_plan_disabled_permissions(self):
        target = User.objects.create_user(username='target', email='target@example.com', password='pw')
        Membership.objects.create(
            user=target,
            group=self.group,
            rosana_role=RosanaRole.TECHNICAL_ADMIN,
            permissions={'create_modify_opportunity': True},
        )
        self.client.force_authenticate(user=self.admin)
        response = self.client.get(f'/api/groups/{self.group.pk}/members/')
        target_data = next(member for member in response.data if member['username'] == 'target')

        self.assertTrue(target_data['permissions']['create_modify_opportunity'])
        self.assertFalse(target_data['permission_entitlements']['create_modify_opportunity'])
        self.assertFalse(target_data['effective_permissions']['create_modify_opportunity'])

    def test_technical_admin_with_delegated_permission_can_edit_member(self):
        Membership.objects.create(
            user=self.other,
            group=self.group,
            rosana_role=RosanaRole.TECHNICAL_ADMIN,
            permissions={'change_user_permissions': True},
        )
        target = User.objects.create_user(username='target', email='target@example.com', password='pw')
        Membership.objects.create(user=target, group=self.group)
        self.client.force_authenticate(user=self.other)
        response = self.client.patch(
            f'/api/groups/{self.group.pk}/members/{target.pk}/',
            {'permissions': {'comment_existing_resources': True}},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_governance_delegation_does_not_require_a_technical_product_role(self):
        PlanFeature.objects.create(plan=self.plan, feature_code='analyze')
        Membership.objects.create(
            user=self.other,
            group=self.group,
            permissions={'change_user_permissions': True},
        )
        self.assertTrue(has_group_permission(self.other, self.group, 'change_user_permissions'))
        self.assertFalse(has_group_permission(self.other, self.group, 'create_modify_opportunity'))

    def test_billing_permission_does_not_grant_billing_role_access(self):
        PlanFeature.objects.create(plan=self.plan, feature_code='manage_billing')
        Membership.objects.create(
            user=self.other,
            group=self.group,
            permissions={'change_subscription_plan': True},
        )
        self.assertFalse(has_group_permission(self.other, self.group, 'change_subscription_plan'))

    def test_group_admin_can_edit_member_role_without_plan_manage_users_feature(self):
        target = User.objects.create_user(username='target', email='target@example.com', password='pw')
        Membership.objects.create(user=target, group=self.group)
        self.client.force_authenticate(user=self.admin)
        response = self.client.patch(
            f'/api/groups/{self.group.pk}/members/{target.pk}/',
            {'rosana_role': RosanaRole.FINANCIAL_ADMIN},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        target_membership = Membership.objects.get(group=self.group, user=target)
        self.assertEqual(target_membership.rosana_role, RosanaRole.FINANCIAL_ADMIN)

    def test_expired_group_admin_cannot_rename_group(self):
        self.subscription.ends_at = timezone.now() - timedelta(days=100)
        self.subscription.save(update_fields=['ends_at'])
        self.client.force_authenticate(user=self.admin)
        response = self.client.patch(
            f'/api/groups/{self.group.pk}/', {'name': 'Renamed'}, format='json'
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)


class GroupCycleTests(GroupsTestCase):
    def test_cannot_reparent_group_to_create_a_cycle(self):
        a = Group.objects.create(name='A', admin=self.admin)
        b = Group.objects.create(name='B', parent=a, admin=self.admin)
        c = Group.objects.create(name='C', parent=b, admin=self.admin)

        self.client.force_authenticate(user=self.admin)
        response = self.client.patch(f'/api/groups/{a.pk}/', {'parent': c.pk}, format='json')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_group_cannot_be_its_own_parent(self):
        a = Group.objects.create(name='A', admin=self.admin)
        self.client.force_authenticate(user=self.admin)
        response = self.client.patch(f'/api/groups/{a.pk}/', {'parent': a.pk}, format='json')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_unrelated_reparenting_is_allowed_when_admin_of_both(self):
        a = Group.objects.create(name='A', admin=self.admin)
        b = Group.objects.create(name='B', admin=self.admin)
        self.client.force_authenticate(user=self.admin)
        response = self.client.patch(f'/api/groups/{b.pk}/', {'parent': a.pk}, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_reparenting_requires_admin_of_new_parent(self):
        a = Group.objects.create(name='A', admin=self.other)
        b = Group.objects.create(name='B', admin=self.admin)
        self.client.force_authenticate(user=self.admin)
        response = self.client.patch(f'/api/groups/{b.pk}/', {'parent': a.pk}, format='json')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('parent', response.data)


class EffectiveMembersTests(GroupsTestCase):
    def test_member_of_subgroup_counts_as_member_of_parent(self):
        parent_admin = User.objects.create_user(username='parent_admin', email='pa@example.com', password='pw')
        child_admin = User.objects.create_user(username='child_admin', email='ca@example.com', password='pw')
        grandchild_admin = User.objects.create_user(
            username='grandchild_admin', email='ga@example.com', password='pw'
        )
        parent = Group.objects.create(name='Agency', admin=parent_admin)
        child = Group.objects.create(name='Department', parent=parent, admin=child_admin)
        grandchild = Group.objects.create(name='Team', parent=child, admin=grandchild_admin)

        Membership.objects.create(user=self.admin, group=parent, roles=['Director'])
        Membership.objects.create(user=self.other, group=grandchild, roles=['Analyst'])

        # Each level's admin counts as a member of that level and everything
        # above it (they're a real member, just via the `admin` FK rather
        # than a Membership row); a group's own admin never leaks *down* into
        # a subgroup's effective membership though.
        parent_member_ids = {u.pk for u in parent.effective_members()}
        self.assertEqual(
            parent_member_ids,
            {parent_admin.pk, child_admin.pk, grandchild_admin.pk, self.admin.pk, self.other.pk},
        )

        child_member_ids = {u.pk for u in child.effective_members()}
        self.assertEqual(child_member_ids, {child_admin.pk, grandchild_admin.pk, self.other.pk})

    def test_member_of_two_subgroups_is_not_duplicated(self):
        parent = Group.objects.create(name='Agency', admin=self.admin)
        child_a = Group.objects.create(name='A', parent=parent, admin=self.admin)
        child_b = Group.objects.create(name='B', parent=parent, admin=self.admin)
        Membership.objects.create(user=self.other, group=child_a)
        Membership.objects.create(user=self.other, group=child_b)

        # self.admin administers all three groups in this hierarchy, so they
        # count as an effective member too, deduplicated across all of them.
        self.assertEqual(list(parent.effective_members()), [self.admin, self.other])


class MembershipTests(GroupsTestCase):
    # Membership-creation tests (invite, request-to-join, accept/decline)
    # live in notifications/tests.py -- Memberships are no longer created
    # directly via this app's API, only via NotificationViewSet.accept.

    def test_membership_db_constraint(self):
        group = Group.objects.create(name='Agency', admin=self.admin)
        Membership.objects.create(user=self.other, group=group)
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Membership.objects.create(user=self.other, group=group)

    def test_admin_can_update_member_roles(self):
        group = Group.objects.create(name='Agency', admin=self.admin)
        Membership.objects.create(user=self.other, group=group, roles=['Analyst'])

        self.client.force_authenticate(user=self.admin)
        response = self.client.patch(
            self.member_detail_url(group, self.other), {'organizational_roles': ['Analyst', 'Lead']}, format='json'
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        membership = Membership.objects.get(group=group, user=self.other)
        self.assertEqual(membership.roles, ['Analyst', 'Lead'])

    def test_admin_can_update_member_rosana_role(self):
        group = Group.objects.create(name='Agency', admin=self.admin)
        Membership.objects.create(user=self.other, group=group)

        self.client.force_authenticate(user=self.admin)
        response = self.client.patch(
            self.member_detail_url(group, self.other),
            {'rosana_role': RosanaRole.FINANCIAL_ADMIN},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        membership = Membership.objects.get(group=group, user=self.other)
        self.assertEqual(membership.rosana_role, RosanaRole.FINANCIAL_ADMIN)

    def test_delegated_permission_cannot_change_rosana_role(self):
        group = Group.objects.create(name='Agency', admin=self.admin)
        editor = User.objects.create_user(username='role-editor', email='role-editor@example.com', password='pw')
        Membership.objects.create(user=editor, group=group, permissions={'change_user_permissions': True})
        Membership.objects.create(user=self.other, group=group)

        self.client.force_authenticate(user=editor)
        response = self.client.patch(
            self.member_detail_url(group, self.other),
            {'rosana_role': RosanaRole.TECHNICAL_ADMIN},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_member_with_permission_can_update_member_permissions(self):
        group = Group.objects.create(name='Agency', admin=self.admin)
        editor = User.objects.create_user(username='editor', email='editor@example.com', password='pw')
        target = User.objects.create_user(username='target', email='target@example.com', password='pw')
        Membership.objects.create(
            user=editor,
            group=group,
            permissions={'change_user_permissions': True},
        )
        Membership.objects.create(user=target, group=group)

        self.client.force_authenticate(user=editor)
        response = self.client.patch(
            self.member_detail_url(group, target),
            {'permissions': {'comment_existing_resources': True}},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        target_membership = Membership.objects.get(group=group, user=target)
        self.assertTrue(target_membership.permissions['comment_existing_resources'])
        self.assertFalse(target_membership.permissions['delete_user'])

    def test_member_cannot_edit_permissions_without_change_permission(self):
        group = Group.objects.create(name='Agency', admin=self.admin)
        Membership.objects.create(user=self.other, group=group)
        target = User.objects.create_user(username='target', email='target@example.com', password='pw')
        Membership.objects.create(user=target, group=group)

        self.client.force_authenticate(user=self.other)
        response = self.client.patch(
            self.member_detail_url(group, target),
            {'permissions': {'comment_existing_resources': True}},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_group_admin_permissions_are_locked(self):
        group = Group.objects.create(name='Agency', admin=self.admin)
        Membership.objects.create(
            user=self.other,
            group=group,
            permissions={'change_user_permissions': True},
        )
        self.client.force_authenticate(user=self.other)
        response = self.client.patch(
            self.member_detail_url(group, self.admin),
            {'permissions': {}},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_member_response_exposes_permissions_and_locked_admin(self):
        group = Group.objects.create(name='Agency', admin=self.admin)
        Membership.objects.create(user=self.other, group=group, permissions={'add_new_user': True})
        self.client.force_authenticate(user=self.admin)
        response = self.client.get(self.members_url(group))
        by_username = {member['username']: member for member in response.data}
        self.assertTrue(by_username['admin']['permissions_locked'])
        self.assertTrue(all(by_username['admin']['permissions'].values()))
        self.assertFalse(by_username['other']['permissions_locked'])
        self.assertTrue(by_username['other']['permissions']['add_new_user'])
        self.assertTrue(by_username['other']['permission_entitlements']['add_new_user'])
        self.assertTrue(by_username['other']['effective_permissions']['add_new_user'])

    def test_non_admin_cannot_update_member_roles(self):
        group = Group.objects.create(name='Agency', admin=self.other)
        Membership.objects.create(user=self.admin, group=group)

        self.client.force_authenticate(user=self.admin)
        response = self.client.patch(
            self.member_detail_url(group, self.admin), {'organizational_roles': ['Lead']}, format='json'
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_admin_can_remove_member(self):
        group = Group.objects.create(name='Agency', admin=self.admin)
        Membership.objects.create(user=self.other, group=group)

        self.client.force_authenticate(user=self.admin)
        response = self.client.delete(self.member_detail_url(group, self.other))
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(Membership.objects.filter(group=group, user=self.other).exists())

    def test_non_admin_cannot_remove_member(self):
        group = Group.objects.create(name='Agency', admin=self.other)
        Membership.objects.create(user=self.admin, group=group)

        self.client.force_authenticate(user=self.admin)
        response = self.client.delete(self.member_detail_url(group, self.admin))
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_list_members_includes_admin_and_direct_members_only(self):
        parent = Group.objects.create(name='Agency', admin=self.admin)
        child = Group.objects.create(name='Team', parent=parent, admin=self.admin)
        Membership.objects.create(user=self.other, group=parent)
        child_member = User.objects.create_user(username='childmember', email='cm@example.com', password='pw')
        Membership.objects.create(user=child_member, group=child)

        self.client.force_authenticate(user=self.admin)
        response = self.client.get(self.members_url(parent))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 2)
        roles_by_username = {row['username']: row['group_admin_status'] for row in response.data}
        self.assertEqual(roles_by_username, {'admin': 'admin', 'other': 'member'})


class LeaveGroupTests(GroupsTestCase):
    def test_member_can_leave_group(self):
        group = Group.objects.create(name='Agency', admin=self.admin)
        Membership.objects.create(user=self.other, group=group)
        self.client.force_authenticate(user=self.other)

        response = self.client.post(f'/api/groups/{group.pk}/leave/')

        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(Membership.objects.filter(group=group, user=self.other).exists())
        self.assertTrue(AuditEvent.objects.filter(action='group.member_left', entity_id=str(group.pk)).exists())

    def test_group_admin_cannot_leave_without_transfer(self):
        group = Group.objects.create(name='Agency', admin=self.admin)
        self.client.force_authenticate(user=self.admin)

        response = self.client.post(f'/api/groups/{group.pk}/leave/')

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        group.refresh_from_db()
        self.assertEqual(group.admin_id, self.admin.pk)

    def test_user_who_is_not_a_direct_member_cannot_leave(self):
        group = Group.objects.create(name='Agency', admin=self.admin)
        self.client.force_authenticate(user=self.other)

        response = self.client.post(f'/api/groups/{group.pk}/leave/')

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)


class SetAdminTests(GroupsTestCase):
    def test_admin_can_promote_a_member(self):
        group = Group.objects.create(name='Agency', admin=self.admin)
        Membership.objects.create(user=self.other, group=group, roles=['Analyst'])

        self.client.force_authenticate(user=self.admin)
        response = self.client.post(self.set_admin_url(group), {'user_id': self.other.pk}, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK)

        group.refresh_from_db()
        self.assertEqual(group.admin_id, self.other.pk)
        # The promoted member's Membership row is gone (admin is tracked via the FK, not Membership)...
        self.assertFalse(Membership.objects.filter(group=group, user=self.other).exists())
        # ...and the outgoing admin becomes a regular member instead of losing access.
        self.assertTrue(Membership.objects.filter(group=group, user=self.admin).exists())
        audit_event = AuditEvent.objects.get(action='group.admin_transferred', entity_id=str(group.pk))
        self.assertEqual(audit_event.actor_id, self.admin.pk)
        self.assertEqual(audit_event.before['admin_id'], self.admin.pk)
        self.assertEqual(audit_event.after['admin_id'], self.other.pk)

    def test_target_must_be_a_current_member(self):
        group = Group.objects.create(name='Agency', admin=self.admin)
        self.client.force_authenticate(user=self.admin)
        response = self.client.post(self.set_admin_url(group), {'user_id': self.other.pk}, format='json')
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_non_admin_cannot_reassign_admin(self):
        group = Group.objects.create(name='Agency', admin=self.other)
        Membership.objects.create(user=self.admin, group=group)
        self.client.force_authenticate(user=self.admin)
        response = self.client.post(self.set_admin_url(group), {'user_id': self.admin.pk}, format='json')
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_inactive_target_cannot_become_admin(self):
        group = Group.objects.create(name='Agency', admin=self.admin)
        Membership.objects.create(user=self.other, group=group)
        self.other.is_active = False
        self.other.save(update_fields=['is_active'])

        self.client.force_authenticate(user=self.admin)
        response = self.client.post(self.set_admin_url(group), {'user_id': self.other.pk}, format='json')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        group.refresh_from_db()
        self.assertEqual(group.admin_id, self.admin.pk)
        self.assertTrue(Membership.objects.filter(group=group, user=self.other).exists())

    def test_unverified_target_cannot_become_admin(self):
        group = Group.objects.create(name='Agency', admin=self.admin)
        Membership.objects.create(user=self.other, group=group)
        self.other.email_verified = False
        self.other.save(update_fields=['email_verified'])

        self.client.force_authenticate(user=self.admin)
        response = self.client.post(self.set_admin_url(group), {'user_id': self.other.pk}, format='json')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        group.refresh_from_db()
        self.assertEqual(group.admin_id, self.admin.pk)
