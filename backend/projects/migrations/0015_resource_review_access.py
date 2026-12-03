from django.db import migrations, models
import django.db.models.deletion
import django.contrib.contenttypes.fields
import django.contrib.contenttypes.models
import django.utils.timezone


class Migration(migrations.Migration):
    dependencies = [
        ('contenttypes', '0002_remove_content_type_name'),
        ('projects', '0022_site_segment_length'),
    ]

    operations = [
        migrations.CreateModel(
            name='ResourceReviewAccess',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('resource_object_id', models.PositiveBigIntegerField()),
                ('permission', models.CharField(choices=[('view', 'View'), ('comment', 'View and comment')], default='view', max_length=10)),
                ('starts_at', models.DateTimeField(default=django.utils.timezone.now)),
                ('ends_at', models.DateTimeField(blank=True, null=True)),
                ('status', models.CharField(choices=[('active', 'Active'), ('revoked', 'Revoked')], default='active', max_length=10)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('modified_at', models.DateTimeField(auto_now=True)),
                ('created_by', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='created_resource_review_access', to='accounts.user')),
                ('invited_user', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='resource_review_access', to='accounts.user')),
                ('resource_content_type', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to='contenttypes.contenttype')),
            ],
            options={'ordering': ['-created_at']},
        ),
        migrations.AddConstraint(
            model_name='resourcereviewaccess',
            constraint=models.UniqueConstraint(condition=models.Q(('status', 'active')), fields=('resource_content_type', 'resource_object_id', 'invited_user'), name='unique_active_resource_review_access'),
        ),
    ]
