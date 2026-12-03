# Based on Week 6 lab (dashboard/views.py)
from django.conf import settings
from django.http import HttpResponse
from django.shortcuts import render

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
