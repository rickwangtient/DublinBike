from django.contrib.gis import admin

from .models import BusRoute, BusStop, BusVehicle, CycleLane, FavouriteStation, Park, Station, UserFavourite


@admin.register(Station)
class StationAdmin(admin.GISModelAdmin):
    list_display = ['name', 'station_id', 'available_bikes', 'bike_stands']
    search_fields = ['name', 'address']


@admin.register(CycleLane)
class CycleLaneAdmin(admin.GISModelAdmin):
    list_display = ['name', 'lane_type']


@admin.register(Park)
class ParkAdmin(admin.GISModelAdmin):
    list_display = ['name']


@admin.register(FavouriteStation)
class FavouriteStationAdmin(admin.ModelAdmin):
    list_display = ['nickname', 'station', 'created_at']


@admin.register(BusRoute)
class BusRouteAdmin(admin.GISModelAdmin):
    list_display = ['short_name', 'name', 'route_id']
    search_fields = ['short_name', 'name']


@admin.register(BusStop)
class BusStopAdmin(admin.GISModelAdmin):
    list_display = ['name', 'stop_id']
    search_fields = ['name', 'stop_id']


@admin.register(BusVehicle)
class BusVehicleAdmin(admin.GISModelAdmin):
    list_display = ['short_name', 'vehicle_id', 'recorded_at']
    search_fields = ['short_name', 'vehicle_id']


@admin.register(UserFavourite)
class UserFavouriteAdmin(admin.ModelAdmin):
    list_display = ['user', 'station', 'created_at']
