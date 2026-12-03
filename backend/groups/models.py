from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import models

from .permissions import default_group_permissions


class RosanaRole(models.TextChoices):
    FINANCIAL_ADMIN = 'financial_admin', 'Financial Admin'
    TECHNICAL_ADMIN = 'technical_admin', 'Technical Admin'
    TECHNICAL_USER = 'technical_user', 'Technical User'
    COMMENTER = 'commenter', 'Commenter'


class OrganizationalRole(models.TextChoices):
    BUDGET_FINANCE = 'budget_finance', 'Budget / Finance'
    ELECTED_OFFICIAL = 'elected_official', 'Elected Official'
    EMERGENCY_MEDICAL_SERVICE = 'emergency_medical_service', 'Emergency Medical Service'
    ENGINEERING = 'engineering', 'Engineering'
    EXECUTIVE_ADMINISTRATOR = 'executive_administrator', 'Executive / Administrator'
    FIRE_SERVICE = 'fire_service', 'Fire Service'
    LAW_ENFORCEMENT = 'law_enforcement', 'Law Enforcement'
    PLANNING = 'planning', 'Planning'
    PUBLIC_HEALTH = 'public_health', 'Public Health'
    PUBLIC_WORKS = 'public_works', 'Public Works'
    ADVISORY_GROUP_MEMBER = 'advisory_group_member', 'Advisory Group Member'
    EXTERNAL_STAKEHOLDER = 'external_stakeholder', 'External Stakeholder'
    OTHER = 'other', 'Other'
    UNSPECIFIED = 'unspecified', 'Unspecified'


class MembershipStatus(models.TextChoices):
    GOOD_STANDING = 'good_standing', 'Good Standing'
    WATCH_CONCERN = 'watch_concern', 'Watch / Concern'
    ARCHIVED = 'archived', 'Archived'
    BANNED_HUMAN = 'banned_human', 'Banned Human'
    BANNED_BOT = 'banned_bot', 'Banned Bot'


def group_creates_cycle(group_pk, candidate_parent):
    """Would setting candidate_parent as group_pk's parent create a cycle?"""
    ancestor = candidate_parent
    while ancestor is not None:
        if ancestor.pk == group_pk:
            return True
        ancestor = ancestor.parent
    return False


class Group(models.Model):
    """An organization or a sub-unit within one (e.g. a department, team)."""

    name = models.CharField(max_length=255)
    parent = models.ForeignKey(
        'self',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='subgroups',
    )
    billing_organization = models.ForeignKey(
        'self',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='billing_units',
        help_text='The organization that owns billing and subscription access for this group.',
    )
    admin = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='administered_groups',
    )
    archived_at = models.DateTimeField(null=True, blank=True)
    archived_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='archived_groups',
    )
    jcodes = models.ManyToManyField('geo.Jcode', related_name='groups', blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    modified_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['name']
        constraints = [
            models.UniqueConstraint(fields=['parent', 'name'], name='unique_group_name_per_parent'),
        ]

    def __str__(self):
        return self.name

    def clean(self):
        # Model-level safety net (Django admin calls full_clean() automatically);
        # the API path enforces the same check explicitly in GroupSerializer.validate().
        if self.parent_id is not None and group_creates_cycle(self.pk, self.parent):
            raise ValidationError({'parent': 'A group cannot be its own ancestor.'})
        if self.billing_organization_id is not None:
            billing_organization = self.billing_organization
            if billing_organization.parent_id is not None:
                raise ValidationError(
                    {'billing_organization': 'The billing organization must be a top-level group.'}
                )
            if self.parent_id is None and self.pk and self.billing_organization_id != self.pk:
                raise ValidationError(
                    {'billing_organization': 'A top-level group must be its own billing organization.'}
                )

    @property
    def is_billing_organization(self):
        return self.billing_organization_id == self.pk

    def save(self, *args, **kwargs):
        # Keep the relationship explicit for every group while preserving the
        # current behavior that a group's billing context follows its parent.
        previous_billing_organization_id = self.billing_organization_id
        if self.parent_id is not None:
            parent_billing_organization_id = Group.objects.filter(
                pk=self.parent_id,
            ).values_list('billing_organization_id', flat=True).first()
            self.billing_organization_id = parent_billing_organization_id or self.parent_id
        elif self.pk is not None:
            self.billing_organization_id = self.pk

        if (
            kwargs.get('update_fields') is not None
            and self.billing_organization_id != previous_billing_organization_id
        ):
            kwargs['update_fields'] = set(kwargs['update_fields']) | {'billing_organization'}

        super().save(*args, **kwargs)

        # A new root group cannot point to itself until its primary key exists.
        if self.parent_id is None and self.billing_organization_id != self.pk:
            type(self).objects.filter(pk=self.pk).update(billing_organization_id=self.pk)
            self.billing_organization_id = self.pk

    def descendant_group_ids(self):
        """This group's id plus every subgroup id, walked level-by-level (no recursive SQL)."""
        ids = [self.pk]
        frontier = [self.pk]
        while frontier:
            frontier = list(Group.objects.filter(parent_id__in=frontier).values_list('pk', flat=True))
            ids.extend(frontier)
        return ids

    def effective_members(self):
        """
        This group's own admin + members, plus every subgroup's admin +
        members. Each group's admin is tracked via the `admin` FK, not a
        Membership row, so it's unioned in separately here.
        """
        User = get_user_model()
        descendant_ids = self.descendant_group_ids()
        member_ids = set(
            Membership.objects.filter(group_id__in=descendant_ids).values_list('user_id', flat=True)
        )
        admin_ids = set(Group.objects.filter(pk__in=descendant_ids).values_list('admin_id', flat=True))
        return User.objects.filter(pk__in=member_ids | admin_ids)


class Membership(models.Model):
    """A user's membership in a Group, titles, and explicit permissions."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='memberships',
    )
    group = models.ForeignKey(Group, on_delete=models.CASCADE, related_name='memberships')
    rosana_role = models.CharField(
        max_length=20,
        choices=RosanaRole.choices,
        default=RosanaRole.COMMENTER,
    )
    # Product roles are intentionally independent flags: a user can be both a
    # Financial Admin and Technical Admin, for example. rosana_role remains as
    # a compatibility field for older clients and historical notifications.
    is_financial_admin = models.BooleanField(default=False)
    is_technical_admin = models.BooleanField(default=False)
    is_technical_user = models.BooleanField(default=False)
    is_commenter = models.BooleanField(default=True)
    organizational_title = models.CharField(max_length=120, blank=True)
    organizational_role = models.CharField(
        max_length=40,
        choices=OrganizationalRole.choices,
        default=OrganizationalRole.UNSPECIFIED,
    )
    status = models.CharField(
        max_length=20,
        choices=MembershipStatus.choices,
        default=MembershipStatus.GOOD_STANDING,
    )
    roles = models.JSONField(default=list, blank=True)
    permissions = models.JSONField(default=default_group_permissions, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    modified_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['group_id']
        constraints = [
            models.UniqueConstraint(fields=['user', 'group'], name='unique_membership_per_user_group'),
        ]

    def __str__(self):
        return f'{self.user_id} in {self.group_id}'

    def save(self, *args, **kwargs):
        # Existing callers still send the single legacy role. Translate it
        # only when no explicit product role has been assigned yet.
        if (
            not self.is_financial_admin
            and not self.is_technical_admin
            and not self.is_technical_user
            and self.rosana_role != RosanaRole.COMMENTER
        ):
            self.is_financial_admin = self.rosana_role == RosanaRole.FINANCIAL_ADMIN
            self.is_technical_admin = self.rosana_role == RosanaRole.TECHNICAL_ADMIN
            self.is_technical_user = self.rosana_role == RosanaRole.TECHNICAL_USER
        if self.is_technical_admin or self.is_technical_user:
            self.is_commenter = True
        super().save(*args, **kwargs)
