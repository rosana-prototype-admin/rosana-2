from django.db import migrations, models


def copy_legacy_counts(apps, schema_editor):
    """Leave legacy rows readable; new imports use primary_counts directly."""
    BaselineDataset = apps.get_model('analytics', 'BaselineDataset')
    for baseline in BaselineDataset.objects.exclude(human_primary=[]).iterator():
        if baseline.primary_counts:
            continue
        human = baseline.human_primary
        vehicle = baseline.vehicle_primary
        if not isinstance(human, list) or len(human) != 5:
            continue
        primary = [
            [
                [list(human[m][a][g]) + [None] for g in range(5)]
                for a in range(7)
            ]
            for m in range(5)
        ]
        if isinstance(vehicle, list) and len(vehicle) == 5:
            for mode, value in enumerate(vehicle):
                primary[mode][6][3][6] = value
        baseline.primary_counts = primary
        baseline.save(update_fields=['primary_counts'])


class Migration(migrations.Migration):
    dependencies = [('analytics', '0001_initial')]

    operations = [
        migrations.AddField(
            model_name='baselinedataset',
            name='primary_counts',
            field=models.JSONField(default=list),
        ),
        migrations.RunPython(copy_legacy_counts, migrations.RunPython.noop),
    ]
