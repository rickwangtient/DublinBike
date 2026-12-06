# Based on Week 6 lab (api/serializers.py). GeoJSON serializers.
from rest_framework import serializers
from rest_framework_gis.serializers import GeoFeatureModelSerializer

from bikes.models import BusRoute, BusStop, BusVehicle, CycleLane, FavouriteStation, Park, Station, UserFavourite


class StationSerializer(GeoFeatureModelSerializer):
    distance_m = serializers.SerializerMethodField()

    class Meta:
        model = Station
        geo_field = 'location'
        fields = [
            'id', 'station_id', 'name', 'address',
            'bike_stands', 'available_bikes', 'available_stands', 'live_updated_at', 'distance_m',
        ]

    def get_distance_m(self, obj):
        distance = getattr(obj, 'distance', None)
        if distance is None:
            return None
        return round(distance.m)


class CycleLaneSerializer(GeoFeatureModelSerializer):
    class Meta:
        model = CycleLane
        geo_field = 'path'
        fields = ['id', 'name', 'lane_type']


class ParkSerializer(GeoFeatureModelSerializer):
    class Meta:
        model = Park
        geo_field = 'area'
        fields = ['id', 'name']


class BusRouteSerializer(GeoFeatureModelSerializer):
    """Part 2. One bus route line."""

    distance_m = serializers.SerializerMethodField()

    class Meta:
        model = BusRoute
        geo_field = 'path'
        fields = ['id', 'route_id', 'short_name', 'name', 'distance_m']

    def get_distance_m(self, obj):
        distance = getattr(obj, 'distance', None)
        if distance is None:
            return None
        return round(distance.m)


class BusStopSerializer(GeoFeatureModelSerializer):
    """Part 2. One bus stop point."""

    class Meta:
        model = BusStop
        geo_field = 'location'
        fields = ['id', 'stop_id', 'name']


class BusStopNearbySerializer(GeoFeatureModelSerializer):
    """Part 4. A bus stop in a location search: distance from the searched point and the routes that pass it.

    routes comes from api.spatial.route_numbers_near (ST_DWithin 20 m of each route line),
    because the stop data has no stop-to-route table. Only used for short lists (5 by default).
    """

    distance_m = serializers.SerializerMethodField()
    routes = serializers.SerializerMethodField()

    class Meta:
        model = BusStop
        geo_field = 'location'
        fields = ['id', 'stop_id', 'name', 'distance_m', 'routes']

    def get_distance_m(self, obj):
        distance = getattr(obj, 'distance', None)
        return None if distance is None else round(distance.m)

    def get_routes(self, obj):
        from .spatial import route_numbers_near

        return route_numbers_near(obj.location)


class BusVehicleSerializer(GeoFeatureModelSerializer):
    """Part 2. One live bus."""

    distance_m = serializers.SerializerMethodField()

    class Meta:
        model = BusVehicle
        geo_field = 'location'
        fields = ['id', 'vehicle_id', 'short_name', 'recorded_at', 'distance_m']

    def get_distance_m(self, obj):
        distance = getattr(obj, 'distance', None)
        if distance is None:
            return None
        return round(distance.m)


class FavouriteStationSerializer(serializers.ModelSerializer):
    station_name = serializers.CharField(source='station.name', read_only=True)

    class Meta:
        model = FavouriteStation
        fields = ['id', 'station', 'station_name', 'nickname', 'notes', 'created_at']


class UserFavouriteSerializer(serializers.ModelSerializer):
    """Part 3. Only `station` is accepted from the client. The user always comes from the login."""

    station_name = serializers.CharField(source='station.name', read_only=True)
    latitude = serializers.SerializerMethodField()
    longitude = serializers.SerializerMethodField()

    class Meta:
        model = UserFavourite
        fields = ['id', 'station', 'station_name', 'latitude', 'longitude', 'created_at']
        read_only_fields = ['id', 'created_at']

    def get_latitude(self, obj):
        return obj.station.location.y

    def get_longitude(self, obj):
        return obj.station.location.x

    def validate_station(self, station):
        user = self.context['request'].user
        if UserFavourite.objects.filter(user=user, station=station).exists():
            raise serializers.ValidationError('This station is already in your favourites.')
        return station
