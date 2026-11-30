# Based on Week 6 lab (dashboard/views.py)
from django.shortcuts import render

from bikes.models import BusRoute, BusStop, CycleLane, Park, Station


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
