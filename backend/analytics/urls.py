from django.urls import path

from . import views


urlpatterns = [
    path('sites/<int:site_pk>/baselines/', views.SiteBaselineListCreateView.as_view(), name='site-baseline-list'),
    path('baselines/<int:pk>/', views.BaselineDetailView.as_view(), name='baseline-detail'),
    path('baselines/<int:pk>/validation/', views.BaselineValidationView.as_view(), name='baseline-validation'),
    path('sites/<int:site_pk>/scenarios/', views.SiteScenarioListCreateView.as_view(), name='site-scenario-list'),
    path('sites/<int:site_pk>/scenarios/compare/', views.SiteScenarioComparisonView.as_view(), name='site-scenario-compare'),
    path('scenarios/<int:pk>/', views.ScenarioDetailView.as_view(), name='scenario-detail'),
    path('scenarios/<int:pk>/sensitivity/', views.ScenarioSensitivityView.as_view(), name='scenario-sensitivity'),
    path('scenarios/<int:pk>/uncertainty/', views.ScenarioUncertaintyView.as_view(), name='scenario-uncertainty'),
]
