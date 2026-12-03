from django.db import migrations, models


def backfill_product_roles(apps, schema_editor):
    Membership = apps.get_model('groups', 'Membership')
    for membership in Membership.objects.all().iterator():
        updates = {
            'is_financial_admin': membership.rosana_role == 'financial_admin',
            'is_technical_admin': membership.rosana_role == 'technical_admin',
            'is_technical_user': membership.rosana_role == 'technical_user',
            'is_commenter': membership.rosana_role in {'commenter', 'technical_admin', 'technical_user'},
        }
        Membership.objects.filter(pk=membership.pk).update(**updates)


class Migration(migrations.Migration):
    dependencies = [
        ('groups', '0009_billing_organization'),
    ]

    operations = [
        migrations.AddField(
            model_name='membership',
            name='is_commenter',
            field=models.BooleanField(default=True),
        ),
        migrations.AddField(
            model_name='membership',
            name='is_financial_admin',
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name='membership',
            name='is_technical_admin',
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name='membership',
            name='is_technical_user',
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name='membership',
            name='organizational_role',
            field=models.CharField(
                choices=[
                    ('budget_finance', 'Budget / Finance'),
                    ('elected_official', 'Elected Official'),
                    ('emergency_medical_service', 'Emergency Medical Service'),
                    ('engineering', 'Engineering'),
                    ('executive_administrator', 'Executive / Administrator'),
                    ('fire_service', 'Fire Service'),
                    ('law_enforcement', 'Law Enforcement'),
                    ('planning', 'Planning'),
                    ('public_health', 'Public Health'),
                    ('public_works', 'Public Works'),
                    ('advisory_group_member', 'Advisory Group Member'),
                    ('external_stakeholder', 'External Stakeholder'),
                    ('other', 'Other'),
                    ('unspecified', 'Unspecified'),
                ],
                default='unspecified',
                max_length=40,
            ),
        ),
        migrations.AddField(
            model_name='membership',
            name='organizational_title',
            field=models.CharField(blank=True, max_length=120),
        ),
        migrations.AddField(
            model_name='membership',
            name='status',
            field=models.CharField(
                choices=[
                    ('good_standing', 'Good Standing'),
                    ('watch_concern', 'Watch / Concern'),
                    ('archived', 'Archived'),
                    ('banned_human', 'Banned Human'),
                    ('banned_bot', 'Banned Bot'),
                ],
                default='good_standing',
                max_length=20,
            ),
        ),
        migrations.RunPython(backfill_product_roles, migrations.RunPython.noop),
    ]
