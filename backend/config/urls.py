"""
URL configuration for config project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.0/topics/http/urls/
"""
from django.contrib import admin
from django.urls import include, path

from . import health

urlpatterns = [
    path('health/', health.liveness, name='health'),
    path('health/ready/', health.readiness, name='health-readiness'),
    path('admin/', admin.site.urls),
    path('api/auth/', include('accounts.urls')),
    path('api/', include('geo.urls')),
    path('api/', include('focusareas.urls')),
    path('api/', include('projects.urls')),
    path('api/', include('discussions.urls')),
    path('api/', include('groups.urls')),
    path('api/', include('notifications.urls')),
    path('api/', include('cmfs.urls')),
    path('api/', include('crashdata.urls')),
    path('api/', include('analytics.urls')),
]
