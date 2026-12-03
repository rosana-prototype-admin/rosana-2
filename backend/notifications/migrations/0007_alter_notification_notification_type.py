from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('notifications', '0006_subscription_warning_message')]

    operations = [
        migrations.AlterField(
            model_name='notification',
            name='notification_type',
            field=models.CharField(
                choices=[
                    ('group_invite', 'Group Invite'),
                    ('group_join_request', 'Group Join Request'),
                    ('subscription_warning', 'Subscription Warning'),
                ], max_length=32,
            ),
        ),
    ]
