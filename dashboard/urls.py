# From Week 6 lab (dashboard/urls.py)
from django.urls import path
from . import views

urlpatterns = [
    path('', views.index, name='dashboard_index'),
    path('manifest.webmanifest', views.pwa_file, {'name': 'manifest.webmanifest'}, name='pwa_manifest'),
    path('sw.js', views.pwa_file, {'name': 'sw.js'}, name='pwa_worker'),
]
