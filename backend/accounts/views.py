from django.db.models import Q
from django.contrib.auth.tokens import default_token_generator
from django.shortcuts import get_object_or_404
from django.utils.encoding import force_str
from django.utils import timezone
from django.utils.http import urlsafe_base64_decode
from rest_framework import generics, permissions, serializers, status
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken

from groups.models import Group
from groups.permissions import has_group_permission
from accounts.audit import record_admin_event
from .email import send_verification_email
from .entitlements import can_use_feature, entitlement_context, is_platform_admin, subscription_access_state
from .lifecycle import subscription_lifecycle_banner
from .models import DeactivationSource, User
from .password_reset import send_password_reset_email
from .serializers import (
    PasswordResetConfirmSerializer,
    PasswordResetRequestSerializer,
    ChangePasswordSerializer,
    DeactivateAccountSerializer,
    RegisterSerializer,
    UserSearchResultSerializer,
    UserSerializer,
)
from .tokens import email_verification_token


class RegisterView(generics.CreateAPIView):
    queryset = User.objects.all()
    serializer_class = RegisterSerializer
    permission_classes = [permissions.AllowAny]

    def perform_create(self, serializer):
        user = serializer.save()
        send_verification_email(user)


class VerifyEmailView(APIView):
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        uid = request.data.get('uid', '')
        token = request.data.get('token', '')
        try:
            user_id = force_str(urlsafe_base64_decode(uid))
            user = User.objects.get(pk=user_id)
        except (TypeError, ValueError, OverflowError, User.DoesNotExist):
            return Response(
                {'detail': 'This verification link is invalid or expired.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not email_verification_token.check_token(user, token):
            return Response(
                {'detail': 'This verification link is invalid or expired.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        user.email_verified = True
        user.is_active = True
        user.save(update_fields=['email_verified', 'is_active'])
        return Response({'detail': 'Your email has been verified. You can now sign in.'})


class PasswordResetRequestView(APIView):
    permission_classes = [permissions.AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'password_reset'

    def post(self, request):
        serializer = PasswordResetRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data['email']
        user = User.objects.filter(
            email__iexact=email,
            email_verified=True,
        ).first()
        if user:
            send_password_reset_email(user)
        return Response({
            'detail': 'If an account exists for that email, a password reset link has been sent.'
        })


class PasswordResetConfirmView(APIView):
    permission_classes = [permissions.AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'password_reset'

    def post(self, request):
        uid = request.data.get('uid', '')
        token = request.data.get('token', '')
        try:
            user_id = force_str(urlsafe_base64_decode(uid))
            user = User.objects.get(pk=user_id)
        except (TypeError, ValueError, OverflowError, User.DoesNotExist):
            return Response(
                {'detail': 'This password reset link is invalid or expired.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not default_token_generator.check_token(user, token):
            return Response(
                {'detail': 'This password reset link is invalid or expired.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        serializer = PasswordResetConfirmSerializer(
            data=request.data,
            context={'user': user},
        )
        try:
            serializer.is_valid(raise_exception=True)
        except serializers.ValidationError:
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        was_inactive = not user.is_active
        can_reactivate = was_inactive and user.deactivation_source in {
            DeactivationSource.SELF,
            None,  # Legacy inactive accounts have no recorded source.
        }
        user.set_password(serializer.validated_data['new_password'])
        update_fields = ['password']
        if can_reactivate:
            user.is_active = True
            user.deactivation_source = None
            user.deactivated_at = None
            update_fields.extend(['is_active', 'deactivation_source', 'deactivated_at'])
        user.save(update_fields=update_fields)
        if can_reactivate:
            detail = 'Your account has been reactivated and your password has been reset. You can now sign in.'
        elif was_inactive:
            detail = 'Your password has been reset. Your account remains inactive; contact an administrator to reactivate it.'
        else:
            detail = 'Your password has been reset. You can now sign in.'
        return Response({'detail': detail})


class MeView(generics.RetrieveUpdateAPIView):
    serializer_class = UserSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_object(self):
        return self.request.user


class MyEntitlementsView(APIView):
    permission_classes = [permissions.IsAuthenticated]
    FEATURE_CODES = (
        'view_existing',
        'comment',
        'analyze',
        'manage_billing',
        'manage_users',
        'manage_groups',
        'delete_resources',
        'create_opportunity',
        'create_modify_project',
        'create_modify_site',
    )

    def get(self, request):
        if is_platform_admin(request.user):
            # Platform administrators may audit subscription details for any
            # organization, even when they are not organization members.
            groups = Group.objects.filter(
                parent__isnull=True,
                archived_at__isnull=True,
            ).select_related('parent')
        else:
            groups = Group.objects.filter(
                Q(admin=request.user) | Q(memberships__user=request.user),
                archived_at__isnull=True,
            ).select_related('parent').distinct()
        records = []
        for group in groups:
            context = entitlement_context(request.user, group)
            platform_admin = is_platform_admin(request.user)
            # Platform administrators have virtual inspection access and do
            # not receive a membership entitlement context. Use the group's
            # subscription only for lifecycle display; feature permissions
            # remain membership/subscription gated below.
            subscription = context.subscription
            if subscription is None and platform_admin:
                subscription = group.subscriptions.select_related('plan').order_by(
                    '-starts_at', '-created_at'
                ).first()
            display_access_state = context.access_state
            if platform_admin and context.rosana_role is None:
                display_access_state = subscription_access_state(subscription)
            from groups.permissions import has_group_permission
            can_create_opportunity = can_use_feature(request.user, 'analyze', group)
            can_create_modify_project = can_use_feature(request.user, 'analyze', group)
            can_create_modify_site = can_use_feature(request.user, 'analyze', group)
            if group.memberships.filter(user=request.user).exists():
                can_create_opportunity = can_create_opportunity and has_group_permission(
                    request.user, group, 'create_modify_opportunity'
                )
                can_create_modify_project = can_create_modify_project and has_group_permission(
                    request.user, group, 'create_modify_project'
                )
                can_create_modify_site = can_create_modify_site and has_group_permission(
                    request.user, group, 'create_modify_site'
                )
            records.append({
                'group_id': group.id,
                'group_name': group.name,
                'organization_id': context.group.id if context.group else group.id,
                'organization_name': context.group.name if context.group else group.name,
                'rosana_role': context.rosana_role,
                'product_roles': sorted(context.product_roles),
                'plan_code': subscription.plan_code if subscription else None,
                'plan_name': subscription.plan.name if subscription and subscription.plan_id else None,
                'access_state': display_access_state,
                'automatic_renewal_status': subscription.automatic_renewal_status if subscription else 'not_applicable',
                'lifecycle_banner': subscription_lifecycle_banner(subscription),
                'has_technical_seat': context.has_technical_seat,
                'is_platform_admin': platform_admin,
                'features': {
                    code: can_use_feature(request.user, code, group)
                    for code in self.FEATURE_CODES
                },
            })
            records[-1]['features']['create_opportunity'] = can_create_opportunity
            records[-1]['features']['create_modify_project'] = can_create_modify_project
            records[-1]['features']['create_modify_site'] = can_create_modify_site
        return Response({'entitlements': records})


class ChangePasswordView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        serializer = ChangePasswordSerializer(data=request.data, context={'request': request})
        serializer.is_valid(raise_exception=True)
        user = request.user
        user.set_password(serializer.validated_data['new_password'])
        user.save(update_fields=['password'])
        return Response({'detail': 'Your password has been changed.'})


def blacklist_all_refresh_tokens(user):
    for token in OutstandingToken.objects.filter(user=user):
        BlacklistedToken.objects.get_or_create(token=token)


class RevokeAllSessionsView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        blacklist_all_refresh_tokens(request.user)
        return Response({'detail': 'All sessions have been signed out.'})


class DeactivateAccountView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        serializer = DeactivateAccountSerializer(data=request.data, context={'request': request})
        serializer.is_valid(raise_exception=True)
        user = request.user
        if is_platform_admin(user):
            raise serializers.ValidationError('Platform administrator accounts cannot be deactivated here.')
        if Group.objects.filter(admin=user, archived_at__isnull=True).exists():
            raise serializers.ValidationError(
                {'detail': 'Transfer administration of every active group before deactivating your account.'}
            )
        user.is_active = False
        user.deactivation_source = DeactivationSource.SELF
        user.deactivated_at = timezone.now()
        user.save(update_fields=['is_active', 'deactivation_source', 'deactivated_at'])
        blacklist_all_refresh_tokens(user)
        record_admin_event(
            request,
            'user.deactivated',
            user,
            after={
                'is_active': False,
                'deactivation_source': user.deactivation_source,
                'deactivated_at': user.deactivated_at.isoformat(),
            },
        )
        return Response({'detail': 'Your account has been deactivated.'})


class UserSearchView(generics.ListAPIView):
    """
    Scoped directory search for finding users to invite.

    Regular users must provide one of ``group_id``, ``opportunity_id``, or a
    jurisdiction they share with an organization. Platform administrators may
    search the directory without a scope.

    - `q` matches (case-insensitive, partial) against username, email, first
      or last name. Requires at least MIN_QUERY_LENGTH characters.
    - `group_id` is used by group administrators/delegated managers inviting a
      user to that group.
    - `opportunity_id` is used by an opportunity manager inviting a member.
    - `jcode` is limited to jurisdictions shared by the requester and another
      organization. Jcode's primary key is the Census place code string, e.g.
      "US1900000000", not an integer.
    - No scope -> empty result for regular users, never the full directory.
    """

    serializer_class = UserSearchResultSerializer
    permission_classes = [permissions.IsAuthenticated]
    MIN_QUERY_LENGTH = 2
    MAX_RESULTS = 20

    def get_queryset(self):
        query = self.request.query_params.get('q', '').strip()
        jcode = self.request.query_params.get('jcode', '').strip()
        group_id = self.request.query_params.get('group_id', '').strip()
        opportunity_id = self.request.query_params.get('opportunity_id', '').strip()

        if not query and not jcode:
            return User.objects.none()

        user = self.request.user
        if group_id and opportunity_id:
            raise PermissionDenied('Search must target either a group or an opportunity, not both.')

        queryset = User.objects.filter(is_active=True).exclude(pk=user.pk)

        if is_platform_admin(user) and not group_id and not opportunity_id and not jcode:
            pass
        elif group_id:
            group = get_object_or_404(Group, pk=group_id, archived_at__isnull=True)
            if not has_group_permission(user, group, 'add_new_user'):
                raise PermissionDenied('You do not have permission to invite users to this group.')
        elif opportunity_id:
            from projects.models import Opportunity
            from projects.permissions import can_invite, enforce_opportunity_membership_write_access

            opportunity = get_object_or_404(
                Opportunity.objects.visible_to(user).select_related('lead_agency', 'manager'),
                pk=opportunity_id,
            )
            enforce_opportunity_membership_write_access(
                user,
                opportunity,
                can_invite(user, opportunity),
                'invite members to this opportunity',
            )
        elif is_platform_admin(user):
            pass
        elif jcode:
            shared_jurisdiction = Group.objects.filter(
                Q(admin_id=user.pk) | Q(memberships__user_id=user.pk),
                archived_at__isnull=True,
                jcodes__id=jcode,
            ).exists()
            if not shared_jurisdiction:
                return User.objects.none()
        else:
            return User.objects.none()

        if jcode:
            queryset = queryset.filter(
                Q(administered_groups__jcodes__id=jcode)
                | Q(memberships__group__jcodes__id=jcode)
            )

        if query:
            if len(query) < self.MIN_QUERY_LENGTH:
                return User.objects.none()
            queryset = queryset.filter(
                Q(username__icontains=query)
                | Q(email__icontains=query)
                | Q(first_name__icontains=query)
                | Q(last_name__icontains=query)
            )

        return queryset.distinct().order_by('username')[: self.MAX_RESULTS]
