from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from .engine import _validate_primary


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
    # Canonical prototype representation: mode x age x gender x KABCUNV.
    # The legacy fields remain readable while existing records transition.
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
                _validate_primary(self.primary_counts)
            else:
                _validate_primary(self.human_primary, self.vehicle_primary)
        except ValueError as exc:
            errors['primary_counts'] = str(exc)
        if errors:
            raise ValidationError(errors)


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
