from django.db import migrations, models
import django.db.models.deletion


def mark_existing_baselines_legacy(apps, schema_editor):
    BaselineDataset = apps.get_model('analytics', 'BaselineDataset')
    BaselineDataset.objects.update(count_contract='legacy')


class Migration(migrations.Migration):
    dependencies = [('analytics', '0002_primary_counts')]

    operations = [
        migrations.AddField(
            model_name='baselinedataset',
            name='count_contract',
            field=models.CharField(
                choices=[('legacy', 'Legacy'), ('rev1g', 'Revision 1G')],
                default='rev1g',
                max_length=8,
            ),
        ),
        migrations.RunPython(
            mark_existing_baselines_legacy,
            migrations.RunPython.noop,
        ),
        migrations.CreateModel(
            name='BaselineCount',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('mode', models.PositiveSmallIntegerField()),
                ('severity', models.CharField(choices=[('K', 'K'), ('A', 'A'), ('B', 'B'), ('C', 'C'), ('U', 'U'), ('N', 'N'), ('V', 'V')], max_length=1)),
                ('age', models.PositiveSmallIntegerField(default=0)),
                ('gender', models.PositiveSmallIntegerField(default=0)),
                ('count', models.FloatField(blank=True, null=True)),
                ('status', models.CharField(choices=[('observed', 'Observed'), ('estimated', 'Estimated'), ('unavailable', 'Unavailable')], default='observed', max_length=12)),
                ('units', models.CharField(default='persons', max_length=16)),
                ('provenance', models.JSONField(blank=True, default=dict)),
                ('baseline', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='counts', to='analytics.baselinedataset')),
            ],
        ),
        migrations.CreateModel(
            name='BaselineSourceAggregate',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('mode', models.PositiveSmallIntegerField()),
                ('severity', models.CharField(choices=[('K', 'K'), ('A', 'A'), ('B', 'B'), ('C', 'C'), ('U', 'U'), ('N', 'N'), ('V', 'V')], max_length=1)),
                ('age', models.PositiveSmallIntegerField(default=0)),
                ('gender', models.PositiveSmallIntegerField(default=0)),
                ('count', models.FloatField(blank=True, null=True)),
                ('units', models.CharField(default='persons', max_length=16)),
                ('is_independent', models.BooleanField(default=True)),
                ('provenance', models.JSONField(blank=True, default=dict)),
                ('baseline', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='source_aggregates', to='analytics.baselinedataset')),
            ],
        ),
        migrations.AddConstraint(
            model_name='baselinecount',
            constraint=models.UniqueConstraint(fields=('baseline', 'mode', 'severity', 'age', 'gender'), name='unique_rev1g_baseline_count_cell'),
        ),
        migrations.AddConstraint(
            model_name='baselinecount',
            constraint=models.CheckConstraint(condition=models.Q(('mode__gte', 1), ('mode__lte', 5)), name='baseline_count_mode_1_to_5'),
        ),
        migrations.AddConstraint(
            model_name='baselinecount',
            constraint=models.CheckConstraint(condition=models.Q(('count__isnull', True)) | models.Q(('count__gte', 0)), name='baseline_count_nonnegative_or_null'),
        ),
        migrations.AddConstraint(
            model_name='baselinecount',
            constraint=models.CheckConstraint(
                condition=(
                    models.Q(('severity', 'V'), ('age', 0), ('gender', 0))
                    | (
                        models.Q(('severity__in', ['K', 'A', 'B', 'C', 'U', 'N']))
                        & models.Q(('age__gte', 1), ('age__lte', 7))
                        & models.Q(('gender__gte', 1), ('gender__lte', 5))
                    )
                ),
                name='baseline_count_valid_cohort_combination',
            ),
        ),
        migrations.AddConstraint(
            model_name='baselinesourceaggregate',
            constraint=models.UniqueConstraint(fields=('baseline', 'mode', 'severity', 'age', 'gender'), name='unique_baseline_source_aggregate'),
        ),
        migrations.AddConstraint(
            model_name='baselinesourceaggregate',
            constraint=models.CheckConstraint(condition=models.Q(('mode__gte', 0), ('mode__lte', 5)), name='source_aggregate_mode_0_to_5'),
        ),
        migrations.AddConstraint(
            model_name='baselinesourceaggregate',
            constraint=models.CheckConstraint(condition=models.Q(('count__isnull', True)) | models.Q(('count__gte', 0)), name='source_aggregate_nonnegative_or_null'),
        ),
    ]
