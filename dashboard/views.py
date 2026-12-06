# Based on Week 6 lab (dashboard/views.py)
from django.conf import settings
from django.contrib.auth import login
from django.contrib.auth.views import LoginView
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.utils.http import url_has_allowed_host_and_scheme

from .forms import RegisterForm

from bikes.models import BusRoute, BusStop, CycleLane, Park, Station


def pwa_file(request, name):
    """Part 2. Serve the manifest and service worker from the site root so a phone can install the app."""
    path = settings.BASE_DIR / 'static' / 'pwa' / name
    kind = 'application/javascript' if name.endswith('.js') else 'application/manifest+json'
    response = HttpResponse(path.read_bytes(), content_type=kind)
    # Browsers should re-check the worker on every visit so a new version is picked up.
    response['Cache-Control'] = 'no-cache'
    if name.endswith('.js'):
        response['Service-Worker-Allowed'] = '/'
    return response


def index(request):
    """Main map page"""
    context = {
        'total_stations': Station.objects.count(),
        'total_lanes': CycleLane.objects.count(),
        'total_parks': Park.objects.count(),
        'total_bus_routes': BusRoute.objects.count(),
        'total_bus_stops': BusStop.objects.count(),
    }
    return render(request, 'dashboard/index.html', context)


@never_cache
def register(request):
    """Part 3. Create an account with Django's built-in form (username and password rules from settings), then log in."""
    if request.user.is_authenticated:
        return redirect('dashboard_index')
    next_url = request.POST.get('next') or request.GET.get('next') or ''
    if not url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        next_url = ''
    form = RegisterForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        user = form.save()
        login(request, user)
        return redirect(next_url or 'dashboard_index')
    return render(request, 'registration/register.html', {'form': form, 'next': next_url})


class ThrottledLoginView(LoginView):
    """Part 5. Django's LoginView, answering 429 Too Many Requests while logins are paused."""

    def form_invalid(self, form):
        response = super().form_invalid(form)
        if getattr(form, 'throttled', False):
            response.status_code = 429
        return response
