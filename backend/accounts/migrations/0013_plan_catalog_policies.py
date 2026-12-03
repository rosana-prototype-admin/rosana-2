from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('accounts', '0012_user_deactivated_at_user_deactivation_source'),
    ]

    operations = [
        migrations.RenameField(
            model_name='plan',
            old_name='enterprise_available',
            new_name='supports_enterprise_contract',
        ),
        migrations.AddField(
            model_name='plan',
            name='commenter_seat_policy',
            field=models.CharField(
                choices=[
                    ('single_user', 'Single user'),
                    ('self_registration', 'Self-registration'),
                    ('technical_admin_approval', 'Technical Admin approval required'),
                ],
                default='self_registration',
                max_length=32,
            ),
        ),
        migrations.AddField(
            model_name='plan',
            name='technical_user_seat_policy',
            field=models.CharField(
                choices=[
                    ('single_user', 'Single user'),
                    ('self_registration', 'Self-registration'),
                    ('technical_admin_approval', 'Technical Admin approval required'),
                ],
                default='technical_admin_approval',
                max_length=32,
            ),
        ),
    ]
