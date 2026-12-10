import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ('geo', '0004_jcode_country_code'),
        ('projects', '0022_site_segment_length'),
    ]

    operations = [
        migrations.CreateModel(
            name='BaselineDataset',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('dataset_key', models.CharField(max_length=100)),
                ('version', models.PositiveIntegerField(default=1)),
                ('scope', models.CharField(choices=[('site', 'Site'), ('area', 'Area')], default='site', max_length=8)),
                ('reference_start', models.DateField(blank=True, null=True)),
                ('reference_end', models.DateField(blank=True, null=True)),
                ('source_type', models.CharField(blank=True, default='', max_length=32)),
                ('source_name', models.CharField(blank=True, default='', max_length=255)),
                ('source_version', models.CharField(blank=True, default='', max_length=100)),
                ('estimation_method', models.CharField(blank=True, default='', max_length=255)),
                ('human_primary', models.JSONField(default=list)),
                ('vehicle_primary', models.JSONField(default=list)),
                ('provenance', models.JSONField(blank=True, default=dict)),
                ('completeness', models.JSONField(blank=True, default=dict)),
                ('uncertainty', models.JSONField(blank=True, default=dict)),
                ('status', models.CharField(choices=[('draft', 'Draft'), ('validated', 'Validated')], default='draft', max_length=10)),
                ('is_current', models.BooleanField(default=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('modified_at', models.DateTimeField(auto_now=True)),
                ('created_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='created_baseline_datasets', to=settings.AUTH_USER_MODEL)),
                ('jcode', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='baseline_datasets', to='geo.jcode')),
                ('site', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name='baseline_datasets', to='projects.site')),
            ],
            options={'ordering': ['-version', '-modified_at']},
        ),
        migrations.CreateModel(
            name='ScenarioRun',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('engine_version', models.CharField(default='p0-1', max_length=32)),
                ('inputs', models.JSONField(default=dict)),
                ('outputs', models.JSONField(default=dict)),
                ('warnings', models.JSONField(blank=True, default=list)),
                ('status', models.CharField(choices=[('completed', 'Completed'), ('failed', 'Failed')], default='completed', max_length=10)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('baseline', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='scenario_runs', to='analytics.baselinedataset')),
                ('created_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='created_scenario_runs', to=settings.AUTH_USER_MODEL)),
                ('site', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='scenario_runs', to='projects.site')),
                ('strategy', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='scenario_runs', to='projects.strategy')),
            ],
            options={'ordering': ['-created_at']},
        ),
        migrations.AddConstraint(
            model_name='baselinedataset',
            constraint=models.UniqueConstraint(fields=('dataset_key', 'version'), name='unique_baseline_dataset_version'),
        ),
    ]
