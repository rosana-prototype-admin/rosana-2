from django.contrib import admin
from django.core.exceptions import ValidationError
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin

from .models import AuditEvent, Contract, Plan, PlanFeature, SubscriptionSeat, User, UserSubscription
from .staff import validate_staff_account_change


@admin.register(User)
class UserAdmin(DjangoUserAdmin):
    fieldsets = DjangoUserAdmin.fieldsets + (
        (
            'Rosana profile',
            {
                'fields': (
                    'secondary_email',
                    'email_verified',
                    'company',
                    'subscription_type',
                )
            },
        ),
    )
    list_display = (
        'username',
        'email',
        'email_verified',
        'company',
        'subscription_type',
        'is_staff',
    )
    list_filter = DjangoUserAdmin.list_filter + ('subscription_type',)
    readonly_fields = ('subscription_type',)

    def save_model(self, request, obj, form, change):
        if change:
            try:
                previous = User.objects.get(pk=obj.pk)
                validate_staff_account_change(
                    previous,
                    is_active=obj.is_active,
                    is_staff=obj.is_staff,
                )
            except User.DoesNotExist:
                pass
        super().save_model(request, obj, form, change)


@admin.register(UserSubscription)
class UserSubscriptionAdmin(admin.ModelAdmin):
    list_display = ('group', 'plan', 'plan_code', 'acquisition_type', 'status', 'seat_limit', 'starts_at', 'ends_at')
    list_filter = ('acquisition_type', 'plan_code', 'status')
    search_fields = ('group__name', 'external_reference')


@admin.register(Plan)
class PlanAdmin(admin.ModelAdmin):
    list_display = (
        'code', 'name', 'self_service_visible', 'supports_enterprise_contract',
        'technical_user_seat_policy', 'commenter_seat_policy', 'active',
    )
    list_filter = ('self_service_visible', 'supports_enterprise_contract', 'active')
    search_fields = ('code', 'name')


@admin.register(PlanFeature)
class PlanFeatureAdmin(admin.ModelAdmin):
    list_display = ('plan', 'feature_code', 'enabled')
    list_filter = ('enabled', 'plan')
    search_fields = ('plan__code', 'feature_code')


@admin.register(Contract)
class ContractAdmin(admin.ModelAdmin):
    list_display = ('title', 'group', 'status', 'starts_at', 'ends_at')
    list_filter = ('status',)
    search_fields = ('title', 'group__name', 'external_reference')


@admin.register(SubscriptionSeat)
class SubscriptionSeatAdmin(admin.ModelAdmin):
    list_display = ('subscription', 'user', 'seat_type', 'assigned_at', 'released_at')
    list_filter = ('seat_type', 'released_at')
    search_fields = ('subscription__group__name', 'user__username', 'user__email')


@admin.register(AuditEvent)
class AuditEventAdmin(admin.ModelAdmin):
    list_display = ('created_at', 'action', 'entity_type', 'entity_id', 'actor', 'group')
    list_filter = ('action', 'entity_type')
    search_fields = ('entity_id', 'actor__username', 'group__name')
    readonly_fields = [field.name for field in AuditEvent._meta.fields]
