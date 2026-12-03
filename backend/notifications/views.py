from django.db.models import Q
from django.shortcuts import get_object_or_404
from rest_framework import mixins, permissions, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from accounts.audit import record_admin_event
from groups.models import Membership, RosanaRole
from groups.permissions import has_group_permission

from .models import Notification
from .serializers import NotificationSerializer


class NotificationViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    serializer_class = NotificationSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        # A notification is only ever visible to whoever must act on it: the
        # invitee for a group_invite, or the group's *current* admin for a
        # group_join_request (resolved dynamically, so it follows admin handoffs).
        user = self.request.user
        return Notification.objects.filter(
            Q(notification_type=Notification.Type.GROUP_INVITE, user=user)
            | Q(notification_type=Notification.Type.GROUP_JOIN_REQUEST, user=user)
            | Q(notification_type=Notification.Type.GROUP_JOIN_REQUEST, group__admin=user)
            | Q(
                notification_type=Notification.Type.GROUP_JOIN_REQUEST,
                group__memberships__user=user,
                group__memberships__permissions__approve_new_user=True,
            )
        ).select_related('group', 'group__admin', 'user').distinct()

    def _resolve(self, request, pk, new_status):
        notification = get_object_or_404(self.get_queryset(), pk=pk)
        if notification.status != Notification.Status.PENDING:
            raise ValidationError('This notification has already been resolved.')

        if notification.notification_type == Notification.Type.GROUP_JOIN_REQUEST and notification.user_id == request.user.pk:
            raise ValidationError('The requester cannot approve or decline their own join request.')

        if new_status == Notification.Status.ACCEPTED:
            group, target_user = notification.group, notification.user
            if notification.notification_type == Notification.Type.GROUP_JOIN_REQUEST and not has_group_permission(
                request.user, group, 'approve_new_user'
            ):
                raise ValidationError('You do not have permission to approve new users in this group.')
            # Re-validate at accept time -- group membership may have
            # changed since this notification was created (e.g. the user
            # already joined via the other pending notification type).
            if target_user.pk == group.admin_id or Membership.objects.filter(group=group, user=target_user).exists():
                raise ValidationError('This user is already a member of the group.')
            if group.parent_id is not None and not Membership.objects.filter(
                group_id=group.parent_id, user=target_user
            ).exists():
                raise ValidationError('This user must be a member of the parent group before joining this subgroup.')
            roles = notification.roles if notification.notification_type == Notification.Type.GROUP_INVITE else []
            group_permissions = notification.permissions if notification.notification_type == Notification.Type.GROUP_INVITE else {}
            rosana_role = notification.rosana_role if notification.notification_type == Notification.Type.GROUP_INVITE else RosanaRole.COMMENTER
            product_role_values = {
                'is_financial_admin': notification.is_financial_admin if notification.notification_type == Notification.Type.GROUP_INVITE else False,
                'is_technical_admin': notification.is_technical_admin if notification.notification_type == Notification.Type.GROUP_INVITE else False,
                'is_technical_user': notification.is_technical_user if notification.notification_type == Notification.Type.GROUP_INVITE else False,
                'is_commenter': notification.is_commenter if notification.notification_type == Notification.Type.GROUP_INVITE else True,
            }
            Membership.objects.create(
                group=group,
                user=target_user,
                rosana_role=rosana_role,
                roles=roles,
                permissions=group_permissions,
                **product_role_values,
            )

        notification.status = new_status
        notification.save(update_fields=['status', 'modified_at'])
        record_admin_event(
            request,
            f'group.join_request_{new_status}',
            notification,
            after={'status': new_status, 'user_id': notification.user_id},
            group=notification.group,
        )
        return Response(self.get_serializer(notification).data)

    @action(detail=True, methods=['post'])
    def accept(self, request, pk=None):
        return self._resolve(request, pk, Notification.Status.ACCEPTED)

    @action(detail=True, methods=['post'])
    def decline(self, request, pk=None):
        return self._resolve(request, pk, Notification.Status.DECLINED)

    @action(detail=True, methods=['post'])
    def cancel(self, request, pk=None):
        notification = get_object_or_404(
            self.get_queryset(),
            pk=pk,
            notification_type=Notification.Type.GROUP_JOIN_REQUEST,
            user=request.user,
            status=Notification.Status.PENDING,
        )
        notification.status = Notification.Status.CANCELED
        notification.save(update_fields=['status', 'modified_at'])
        record_admin_event(
            request,
            'group.join_request_canceled',
            notification,
            after={'status': Notification.Status.CANCELED, 'user_id': notification.user_id},
            group=notification.group,
        )
        return Response(self.get_serializer(notification).data)
