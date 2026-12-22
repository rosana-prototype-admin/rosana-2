from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('cmfs', '0014_strategy_parameter_metadata'),
    ]

    operations = [
        migrations.AddField(
            model_name='cmfmetadata',
            name='applicability_factors',
            field=models.JSONField(blank=True, default=list),
        ),
    ]
