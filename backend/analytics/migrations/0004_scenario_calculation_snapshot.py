from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('analytics', '0003_rev1g_baseline_cells'),
    ]

    operations = [
        migrations.AddField(
            model_name='scenariorun',
            name='calculation_fingerprint',
            field=models.CharField(blank=True, default='', max_length=64),
        ),
        migrations.AddField(
            model_name='scenariorun',
            name='calculation_snapshot',
            field=models.JSONField(blank=True, default=dict),
        ),
    ]
