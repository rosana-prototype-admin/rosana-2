from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('notifications', '0004_notification_rosana_role'),
    ]

    operations = [
        migrations.AddField(
            model_name='notification', name='is_commenter', field=models.BooleanField(default=True),
        ),
        migrations.AddField(
            model_name='notification', name='is_financial_admin', field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name='notification', name='is_technical_admin', field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name='notification', name='is_technical_user', field=models.BooleanField(default=False),
        ),
    ]
