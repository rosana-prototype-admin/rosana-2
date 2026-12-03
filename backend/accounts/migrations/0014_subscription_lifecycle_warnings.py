from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('accounts', '0013_plan_catalog_policies')]

    operations = [
        migrations.AddField(
            model_name='usersubscription', name='automatic_renewal_status',
            field=models.CharField(
                choices=[('unknown', 'Unknown'), ('enabled', 'Enabled'), ('disabled', 'Disabled'), ('not_applicable', 'Not applicable')],
                default='unknown', max_length=20,
            ),
        ),
        migrations.CreateModel(
            name='SubscriptionWarning',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('warning_code', models.CharField(max_length=40)),
                ('scheduled_for', models.DateTimeField()),
                ('sent_at', models.DateTimeField(blank=True, null=True)),
                ('recipients', models.JSONField(blank=True, default=list)),
                ('message', models.TextField()),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('subscription', models.ForeignKey(on_delete=models.deletion.CASCADE, related_name='warnings', to='accounts.usersubscription')),
            ],
            options={'ordering': ['scheduled_for', 'id']},
        ),
        migrations.AddConstraint(
            model_name='subscriptionwarning',
            constraint=models.UniqueConstraint(fields=('subscription', 'warning_code'), name='unique_subscription_warning_code'),
        ),
    ]
