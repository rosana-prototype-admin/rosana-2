from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from .engine import _validate_primary, validate_legacy_combined


class BaselineDataset(models.Model):
    """A versioned BCC dataset used as the starting point for calculations.

    The primary arrays are stored in the same JSON shape consumed by the
    calculation engine.  A new source or correction creates a new version;
    existing scenario runs retain the baseline they used.
    """

    class Scope(models.TextChoices):
        SITE = 'site', 'Site'
        AREA = 'area', 'Area'

    class Status(models.TextChoices):
        DRAFT = 'draft', 'Draft'
        VALIDATED = 'validated', 'Validated'

    class Contract(models.TextChoices):
        LEGACY = 'legacy', 'Legacy'
        REV1G = 'rev1g', 'Revision 1G'

    dataset_key = models.CharField(max_length=100)
    version = models.PositiveIntegerField(default=1)
    scope = models.CharField(max_length=8, choices=Scope.choices, default=Scope.SITE)
    site = models.ForeignKey(
        'projects.Site', on_delete=models.CASCADE, null=True, blank=True, related_name='baseline_datasets'
    )
    jcode = models.ForeignKey(
        'geo.Jcode', on_delete=models.PROTECT, null=True, blank=True, related_name='baseline_datasets'
    )
    reference_start = models.DateField(null=True, blank=True)
    reference_end = models.DateField(null=True, blank=True)
    source_type = models.CharField(max_length=32, blank=True, default='')
    source_name = models.CharField(max_length=255, blank=True, default='')
    source_version = models.CharField(max_length=100, blank=True, default='')
    estimation_method = models.CharField(max_length=255, blank=True, default='')
    count_contract = models.CharField(max_length=8, choices=Contract.choices, default=Contract.REV1G)
    # Legacy JSON fields remain readable while Rev1G BaselineCount rows become
    # the authoritative independent-cell representation.
    primary_counts = models.JSONField(default=list)
    human_primary = models.JSONField(default=list)
    vehicle_primary = models.JSONField(default=list)
    provenance = models.JSONField(default=dict, blank=True)
    completeness = models.JSONField(default=dict, blank=True)
    uncertainty = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT)
    is_current = models.BooleanField(default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='created_baseline_datasets',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    modified_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-version', '-modified_at']
        constraints = [
            models.UniqueConstraint(fields=['dataset_key', 'version'], name='unique_baseline_dataset_version'),
        ]

    def clean(self):
        errors = {}
        if self.scope == self.Scope.SITE:
            if self.site_id is None:
                errors['site'] = 'A site baseline must reference a Site.'
            if self.jcode_id is not None:
                errors['jcode'] = 'A site baseline cannot also reference a Jcode.'
        elif self.scope == self.Scope.AREA:
            if self.jcode_id is None:
                errors['jcode'] = 'An area baseline must reference a Jcode.'
            if self.site_id is not None:
                errors['site'] = 'An area baseline cannot also reference a Site.'
        try:
            if self.primary_counts:
                try:
                    validate_legacy_combined(self.primary_counts)
                except ValueError:
                    _validate_primary(self.primary_counts)
            else:
                _validate_primary(self.human_primary, self.vehicle_primary)
        except ValueError as exc:
            errors['primary_counts'] = str(exc)
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        if self.pk:
            previous = type(self).objects.get(pk=self.pk)
            if previous.status == self.Status.VALIDATED:
                changed = []
                for field in self._meta.concrete_fields:
                    if field.name in {'modified_at'}:
                        continue
                    if getattr(previous, field.name) != getattr(self, field.name):
                        changed.append(field.name)
                if changed:
                    raise ValidationError(
                        'Validated baselines are immutable; create a new version instead.'
                    )
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        if self.status == self.Status.VALIDATED:
            raise ValidationError('Validated baselines are immutable and cannot be deleted.')
        return super().delete(*args, **kwargs)


class BaselineCount(models.Model):
    """One independent Rev1G human or vehicle baseline cell."""

    class Status(models.TextChoices):
        OBSERVED = 'observed', 'Observed'
        ESTIMATED = 'estimated', 'Estimated'
        UNAVAILABLE = 'unavailable', 'Unavailable'

    class Severity(models.TextChoices):
        K = 'K', 'K'
        A = 'A', 'A'
        B = 'B', 'B'
        C = 'C', 'C'
        U = 'U', 'U'
        N = 'N', 'N'
        V = 'V', 'V'

    baseline = models.ForeignKey(BaselineDataset, on_delete=models.CASCADE, related_name='counts')
    mode = models.PositiveSmallIntegerField()
    severity = models.CharField(max_length=1, choices=Severity.choices)
    age = models.PositiveSmallIntegerField(default=0)
    gender = models.PositiveSmallIntegerField(default=0)
    count = models.FloatField(null=True, blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.OBSERVED)
    units = models.CharField(max_length=16, default='persons')
    provenance = models.JSONField(default=dict, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['baseline', 'mode', 'severity', 'age', 'gender'],
                name='unique_rev1g_baseline_count_cell',
            ),
            models.CheckConstraint(
                condition=models.Q(mode__gte=1, mode__lte=5),
                name='baseline_count_mode_1_to_5',
            ),
            models.CheckConstraint(
                condition=models.Q(count__isnull=True) | models.Q(count__gte=0),
                name='baseline_count_nonnegative_or_null',
            ),
            models.CheckConstraint(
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
        ]


class BaselineSourceAggregate(models.Model):
    """Independent source total retained for reconciliation and provenance."""

    baseline = models.ForeignKey(BaselineDataset, on_delete=models.CASCADE, related_name='source_aggregates')
    mode = models.PositiveSmallIntegerField()
    severity = models.CharField(max_length=1, choices=BaselineCount.Severity.choices)
    age = models.PositiveSmallIntegerField(default=0)
    gender = models.PositiveSmallIntegerField(default=0)
    count = models.FloatField(null=True, blank=True)
    units = models.CharField(max_length=16, default='persons')
    is_independent = models.BooleanField(default=True)
    provenance = models.JSONField(default=dict, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['baseline', 'mode', 'severity', 'age', 'gender'],
                name='unique_baseline_source_aggregate',
            ),
            models.CheckConstraint(
                condition=models.Q(mode__gte=0, mode__lte=5),
                name='source_aggregate_mode_0_to_5',
            ),
            models.CheckConstraint(
                condition=models.Q(count__isnull=True) | models.Q(count__gte=0),
                name='source_aggregate_nonnegative_or_null',
            ),
        ]


class ScenarioRun(models.Model):
    """An auditable P0 calculation against one immutable baseline version."""

    class Status(models.TextChoices):
        COMPLETED = 'completed', 'Completed'
        FAILED = 'failed', 'Failed'

    site = models.ForeignKey('projects.Site', on_delete=models.CASCADE, related_name='scenario_runs')
    baseline = models.ForeignKey(BaselineDataset, on_delete=models.PROTECT, related_name='scenario_runs')
    strategy = models.ForeignKey(
        'projects.Strategy', on_delete=models.SET_NULL, null=True, blank=True, related_name='scenario_runs'
    )
    engine_version = models.CharField(max_length=32, default='p0-1')
    inputs = models.JSONField(default=dict)
    calculation_snapshot = models.JSONField(default=dict, blank=True)
    calculation_fingerprint = models.CharField(max_length=64, blank=True, default='')
    outputs = models.JSONField(default=dict)
    warnings = models.JSONField(default=list, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.COMPLETED)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='created_scenario_runs',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
