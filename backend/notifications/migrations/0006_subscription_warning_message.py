from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('notifications', '0005_notification_product_roles')]

    operations = [
        migrations.AddField(
            model_name='notification', name='message',
            field=models.TextField(blank=True),
        ),
    ]
