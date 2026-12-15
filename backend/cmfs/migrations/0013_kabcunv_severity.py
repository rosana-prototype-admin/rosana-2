from django.db import migrations, models


SEVERITIES = ('K', 'A', 'B', 'C', 'U', 'N', 'V')


def migrate_property_damage_to_vehicle(apps, schema_editor):
    CMFCoefficient = apps.get_model('cmfs', 'CMFCoefficient')
    for coefficient in CMFCoefficient.objects.filter(severity='O').iterator():
        coefficient.severity = 'V'
        coefficient.save(update_fields=['severity'])

    for cmf_id in CMFCoefficient.objects.values_list('cmf_id', flat=True).distinct():
        existing = set(
            CMFCoefficient.objects.filter(cmf_id=cmf_id).values_list('travel_mode', 'severity')
        )
        missing = [
            CMFCoefficient(
                cmf_id=cmf_id,
                travel_mode=travel_mode,
                severity=severity,
                coefficient_a=0.0,
                coefficient_b=0.0,
                coefficient_c=1.0,
            )
            for travel_mode in range(1, 6)
            for severity in SEVERITIES
            if (travel_mode, severity) not in existing
        ]
        CMFCoefficient.objects.bulk_create(missing)


class Migration(migrations.Migration):
    dependencies = [('cmfs', '0012_seed_intervention_cmfs')]

    operations = [
        migrations.AlterField(
            model_name='cmfcoefficient',
            name='severity',
            field=models.CharField(
                choices=[
                    ('K', 'Fatal'), ('A', 'Serious'), ('B', 'Minor'),
                    ('C', 'Possible'), ('U', 'Unspecified'),
                    ('N', 'No reported injury'), ('V', 'Damaged vehicles'),
                ],
                max_length=1,
            ),
        ),
        migrations.RunPython(migrate_property_damage_to_vehicle, migrations.RunPython.noop),
    ]
