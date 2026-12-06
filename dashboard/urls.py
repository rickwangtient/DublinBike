# From Week 6 lab (dashboard/urls.py)
from django.contrib.auth import views as auth_views
from django.urls import path
from . import views
from .forms import LoginForm

urlpatterns = [
    path('', views.index, name='dashboard_index'),
    path('manifest.webmanifest', views.pwa_file, {'name': 'manifest.webmanifest'}, name='pwa_manifest'),
    path('sw.js', views.pwa_file, {'name': 'sw.js'}, name='pwa_worker'),
    # Part 3. Login, logout and register. The map page stays public.
    path('accounts/login/', views.ThrottledLoginView.as_view(authentication_form=LoginForm, redirect_authenticated_user=True), name='login'),  # Part 5: throttled
    path('accounts/logout/', auth_views.LogoutView.as_view(), name='logout'),
    path('accounts/register/', views.register, name='register'),
]
