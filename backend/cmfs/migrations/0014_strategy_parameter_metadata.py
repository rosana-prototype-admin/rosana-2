from django.db import migrations, models


DEFAULT_PARAMETERS = [
    {
        'key': 'ir0', 'label': 'Existing implementation rate', 'units': 'fraction',
        'type': 'number', 'required': True, 'default': 0.0, 'minimum': 0.0, 'maximum': 1.0,
    },
    {
        'key': 'ir1', 'label': 'Proposed implementation rate', 'units': 'fraction',
        'type': 'number', 'required': True, 'default': 1.0, 'minimum': 0.0, 'maximum': 1.0,
    },
    {
        'key': 'human_af', 'label': 'Human applicable fraction', 'units': 'fraction',
        'type': 'number', 'required': True, 'default': 1.0, 'minimum': 0.0, 'maximum': 1.0,
    },
    {
        'key': 'vehicle_af', 'label': 'Vehicle applicable fraction', 'units': 'fraction',
        'type': 'number', 'required': True, 'default': 1.0, 'minimum': 0.0, 'maximum': 1.0,
    },
]


def seed_parameter_metadata(apps, schema_editor):
    CMFMetadata = apps.get_model('cmfs', 'CMFMetadata')
    for metadata in CMFMetadata.objects.select_related('cmf'):
        if not metadata.parameter_metadata:
            metadata.parameter_metadata = DEFAULT_PARAMETERS
        if metadata.evidence_status == 'unknown' and metadata.cmf.is_builtin:
            metadata.evidence_status = 'illustrative'
        if not metadata.reference_condition:
            metadata.reference_condition = 'Reference condition is defined by the CMF source.'
        metadata.save(update_fields=[
            'parameter_metadata', 'evidence_status', 'reference_condition',
        ])


class Migration(migrations.Migration):

    dependencies = [
        ('cmfs', '0013_kabcunv_severity'),
    ]

    operations = [
        migrations.AddField(
            model_name='cmfmetadata',
            name='calibration_domain',
            field=models.JSONField(blank=True, default=dict),
        ),
        migrations.AddField(
            model_name='cmfmetadata',
            name='evidence_status',
            field=models.CharField(
                choices=[
                    ('unknown', 'Unknown'),
                    ('illustrative', 'Illustrative'),
                    ('validated', 'Validated'),
                ],
                default='unknown',
                max_length=16,
            ),
        ),
        migrations.AddField(
            model_name='cmfmetadata',
            name='parameter_metadata',
            field=models.JSONField(blank=True, default=list),
        ),
        migrations.AddField(
            model_name='cmfmetadata',
            name='reference_condition',
            field=models.CharField(blank=True, default='', max_length=255),
        ),
        migrations.RunPython(seed_parameter_metadata, migrations.RunPython.noop),
    ]
