from django.conf import settings
from django.db import models

from groups.permissions import default_group_permissions
from groups.models import RosanaRole


class Notification(models.Model):
    """A pending, accept/decline-able request tied to a Group."""

    class Type(models.TextChoices):
        GROUP_INVITE = 'group_invite', 'Group Invite'
        GROUP_JOIN_REQUEST = 'group_join_request', 'Group Join Request'
        SUBSCRIPTION_WARNING = 'subscription_warning', 'Subscription Warning'

    class Status(models.TextChoices):
        PENDING = 'pending', 'Pending'
        ACCEPTED = 'accepted', 'Accepted'
        DECLINED = 'declined', 'Declined'
        CANCELED = 'canceled', 'Canceled'

    notification_type = models.CharField(max_length=32, choices=Type.choices)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PENDING)
    group = models.ForeignKey('groups.Group', on_delete=models.CASCADE, related_name='notifications')
    # The invitee (GROUP_INVITE) or the requester (GROUP_JOIN_REQUEST) -- the
    # one human whose membership is at stake.
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='group_notifications'
    )
    roles = models.JSONField(default=list, blank=True)  # only meaningful for GROUP_INVITE; applied on accept
    permissions = models.JSONField(default=default_group_permissions, blank=True)  # only meaningful for GROUP_INVITE
    rosana_role = models.CharField(
        max_length=20,
        choices=RosanaRole.choices,
        default=RosanaRole.COMMENTER,
    )
    is_financial_admin = models.BooleanField(default=False)
    is_technical_admin = models.BooleanField(default=False)
    is_technical_user = models.BooleanField(default=False)
    is_commenter = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    modified_at = models.DateTimeField(auto_now=True)
    message = models.TextField(blank=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.UniqueConstraint(
                fields=['group', 'user', 'notification_type'],
                condition=models.Q(status='pending'),
                name='unique_pending_group_notification',
            ),
        ]

    def __str__(self):
        return f'{self.notification_type} for {self.user_id} on {self.group_id} ({self.status})'
