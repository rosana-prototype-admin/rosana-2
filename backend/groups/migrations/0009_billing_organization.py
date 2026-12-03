import django.db.models.deletion
from django.db import migrations, models


def populate_billing_organizations(apps, schema_editor):
    Group = apps.get_model('groups', 'Group')
    groups = {
        group.pk: {
            'parent_id': group.parent_id,
            'billing_organization_id': group.billing_organization_id,
        }
        for group in Group.objects.all().only('pk', 'parent_id', 'billing_organization_id')
    }

    def billing_organization_id(group_id, trail=None):
        trail = trail or set()
        if group_id in trail:
            raise RuntimeError('Cannot backfill billing organizations across a group cycle.')
        group = groups[group_id]
        if group['billing_organization_id'] is not None:
            return group['billing_organization_id']
        if group['parent_id'] is None:
            organization_id = group_id
        else:
            organization_id = billing_organization_id(group['parent_id'], trail | {group_id})
        group['billing_organization_id'] = organization_id
        return organization_id

    for group_id in groups:
        organization_id = billing_organization_id(group_id)
        Group.objects.filter(pk=group_id).update(billing_organization_id=organization_id)


class Migration(migrations.Migration):
    dependencies = [
        ('groups', '0008_rename_organization_role_to_rosana_role'),
    ]

    operations = [
        migrations.AddField(
            model_name='group',
            name='billing_organization',
            field=models.ForeignKey(
                blank=True,
                help_text='The organization that owns billing and subscription access for this group.',
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name='billing_units',
                to='groups.group',
            ),
        ),
        migrations.RunPython(populate_billing_organizations, migrations.RunPython.noop),
    ]
