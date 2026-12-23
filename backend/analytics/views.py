from django.shortcuts import get_object_or_404
from rest_framework import permissions
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from projects.models import Site
from projects.permissions import can_read, enforce_site_write_access

from .models import BaselineDataset, ScenarioRun
from .provenance import build_scenario_snapshot, fingerprint_snapshot
from .serializers import BaselineDatasetSerializer, ScenarioRunSerializer
from .services import (
    compare_scenario_runs,
    evaluate_p0,
    sensitivity_analysis,
    uncertainty_interval_analysis,
    validate_baseline,
    validate_strategy_inputs,
)


class SiteScopedView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get_site(self, request, site_pk):
        site = get_object_or_404(
            Site.objects.select_related('project__opportunity__lead_agency'), pk=site_pk
        )
        if not can_read(request.user, site.get_opportunity()):
            raise PermissionDenied('You do not have access to this Site.')
        return site

    def require_write(self, request, site):
        enforce_site_write_access(request.user, site.get_opportunity())


class SiteBaselineListCreateView(SiteScopedView):
    def get(self, request, site_pk):
        site = self.get_site(request, site_pk)
        rows = BaselineDataset.objects.filter(site=site).prefetch_related('counts', 'source_aggregates')
        return Response(BaselineDatasetSerializer(rows, many=True).data)

    def post(self, request, site_pk):
        site = self.get_site(request, site_pk)
        self.require_write(request, site)
        serializer = BaselineDatasetSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        baseline_data = dict(serializer.validated_data)
        baseline_data.update(site=site, created_by=request.user, scope=BaselineDataset.Scope.SITE)
        baseline = BaselineDataset(**baseline_data)
        baseline.full_clean()
        baseline.save()
        return Response(BaselineDatasetSerializer(baseline).data, status=201)


class BaselineDetailView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get_object(self, request, pk):
        baseline = get_object_or_404(
            BaselineDataset.objects.select_related('site__project__opportunity__lead_agency')
            .prefetch_related('counts', 'source_aggregates'),
            pk=pk,
        )
        if baseline.site_id is None or not can_read(request.user, baseline.site.get_opportunity()):
            raise PermissionDenied('You do not have access to this baseline.')
        return baseline

    def get(self, request, pk):
        return Response(BaselineDatasetSerializer(self.get_object(request, pk)).data)


class BaselineValidationView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, pk):
        baseline = get_object_or_404(
            BaselineDataset.objects.select_related('site__project__opportunity__lead_agency')
            .prefetch_related('counts', 'source_aggregates'),
            pk=pk,
        )
        if baseline.site_id is None or not can_read(request.user, baseline.site.get_opportunity()):
            raise PermissionDenied('You do not have access to this baseline.')
        return Response(validate_baseline(baseline))


class SiteScenarioListCreateView(SiteScopedView):
    def get(self, request, site_pk):
        site = self.get_site(request, site_pk)
        rows = ScenarioRun.objects.filter(site=site).select_related('baseline', 'strategy')
        return Response(ScenarioRunSerializer(rows, many=True).data)

    def post(self, request, site_pk):
        site = self.get_site(request, site_pk)
        self.require_write(request, site)
        serializer = ScenarioRunSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        baseline = serializer.validated_data['baseline']
        if baseline.site_id != site.pk:
            raise ValidationError({'baseline': 'The baseline must belong to this Site.'})
        strategy = serializer.validated_data.get('strategy')
        if strategy is not None and strategy.site_id != site.pk:
            raise ValidationError({'strategy': 'The strategy must belong to this Site.'})
        inputs = serializer.validated_data['inputs']
        try:
            validate_strategy_inputs(strategy, inputs)
            calculation_snapshot = build_scenario_snapshot(baseline, strategy, inputs)
            outputs = evaluate_p0(baseline, inputs, strategy=strategy)
        except (TypeError, ValueError, KeyError) as exc:
            raise ValidationError({'inputs': str(exc)}) from exc
        run = ScenarioRun.objects.create(
            site=site,
            baseline=baseline,
            strategy=strategy,
            engine_version='p0-2',
            inputs=inputs,
            calculation_snapshot=calculation_snapshot,
            calculation_fingerprint=fingerprint_snapshot(calculation_snapshot),
            outputs=outputs,
            warnings=outputs.get('warnings', []),
            created_by=request.user,
        )
        return Response(ScenarioRunSerializer(run).data, status=201)


class SiteScenarioComparisonView(SiteScopedView):
    def get(self, request, site_pk):
        site = self.get_site(request, site_pk)
        raw_ids = request.query_params.get('run_ids', '')
        if not raw_ids:
            raise ValidationError({'run_ids': 'Provide comma-separated scenario run IDs to compare.'})
        try:
            run_ids = [int(value.strip()) for value in raw_ids.split(',') if value.strip()]
        except ValueError as exc:
            raise ValidationError({'run_ids': 'Scenario run IDs must be integers.'}) from exc
        if len(run_ids) < 2:
            raise ValidationError({'run_ids': 'Provide at least two scenario run IDs to compare.'})
        if len(set(run_ids)) != len(run_ids):
            raise ValidationError({'run_ids': 'Scenario run IDs must be unique.'})
        rows = ScenarioRun.objects.filter(
            site=site, pk__in=run_ids,
        ).select_related('baseline', 'strategy__intervention_type')
        by_id = {row.pk: row for row in rows}
        missing = [run_id for run_id in run_ids if run_id not in by_id]
        if missing:
            raise ValidationError({'run_ids': f'Scenario run(s) not found for this Site: {missing}.'})
        ordered = [by_id[run_id] for run_id in run_ids]
        try:
            report = compare_scenario_runs(ordered)
        except ValueError as exc:
            raise ValidationError({'run_ids': str(exc)}) from exc
        return Response(report)


class ScenarioDetailView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, pk):
        run = get_object_or_404(
            ScenarioRun.objects.select_related('site__project__opportunity__lead_agency', 'baseline', 'strategy'),
            pk=pk,
        )
        if not can_read(request.user, run.site.get_opportunity()):
            raise PermissionDenied('You do not have access to this scenario.')
        return Response(ScenarioRunSerializer(run).data)


class ScenarioSensitivityView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk):
        run = get_object_or_404(
            ScenarioRun.objects.select_related(
                'site__project__opportunity__lead_agency', 'baseline', 'strategy__intervention_type'
            ).prefetch_related('baseline__counts', 'baseline__source_aggregates'),
            pk=pk,
        )
        if not can_read(request.user, run.site.get_opportunity()):
            raise PermissionDenied('You do not have access to this scenario.')
        try:
            report = sensitivity_analysis(run, request.data.get('parameters'))
        except (TypeError, ValueError, KeyError) as exc:
            raise ValidationError({'parameters': str(exc)}) from exc
        return Response(report)


class ScenarioUncertaintyView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk):
        run = get_object_or_404(
            ScenarioRun.objects.select_related(
                'site__project__opportunity__lead_agency', 'baseline', 'strategy__intervention_type'
            ).prefetch_related('baseline__counts', 'baseline__source_aggregates'),
            pk=pk,
        )
        if not can_read(request.user, run.site.get_opportunity()):
            raise PermissionDenied('You do not have access to this scenario.')
        try:
            report = uncertainty_interval_analysis(run, request.data.get('parameters'))
        except (TypeError, ValueError, KeyError) as exc:
            raise ValidationError({'parameters': str(exc)}) from exc
        return Response(report)
