# Based on Week 6 lab (api/views.py). nearby is the Week 6 proximity search.
import os
from datetime import datetime, timedelta, timezone as dt_timezone

import requests
from django.contrib.gis.db.models.functions import Distance, Transform
from django.contrib.gis.geos import Point
from django.contrib.gis.measure import D
from django.db.models import Max
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.views.decorators.csrf import ensure_csrf_cookie
from rest_framework import mixins, status, viewsets
from rest_framework.authentication import SessionAuthentication
from rest_framework.decorators import action, api_view, authentication_classes, permission_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from bikes.models import BusRoute, BusStop, BusVehicle, CycleLane, FavouriteStation, Park, Station, UserFavourite
from .serializers import (
    BusRouteSerializer,
    BusStopSerializer,
    BusVehicleSerializer,
    CycleLaneSerializer,
    FavouriteStationSerializer,
    UserFavouriteSerializer,
    ParkSerializer,
    StationSerializer,
)


# UTM zone 29N. Ireland is in this zone, and the units are metres.
NEARBY_SRID = 32629


def parse_point(request):
    """Read lat and lng from the query string. Both are required and must be valid WGS84 values."""
    lat = request.query_params.get('lat')
    lng = request.query_params.get('lng')
    if lat in (None, '') or lng in (None, ''):
        return None, Response(
            {'error': 'lat and lng parameters are required'},
            status=status.HTTP_400_BAD_REQUEST,
        )
    try:
        lat_f, lng_f = float(lat), float(lng)
    except (ValueError, TypeError):
        return None, Response(
            {'error': 'Invalid coordinates or distance'},
            status=status.HTTP_400_BAD_REQUEST,
        )
    if not (-90 <= lat_f <= 90 and -180 <= lng_f <= 180):
        return None, Response(
            {'error': 'Invalid coordinates or distance'},
            status=status.HTTP_400_BAD_REQUEST,
        )
    return Point(lng_f, lat_f, srid=4326), None


def parse_limit(request):
    """Optional ?limit=N, capped at 100. None means return every match."""
    raw = request.query_params.get('limit')
    if raw in (None, ''):
        return None
    limit = int(raw)
    if limit < 1:
        raise ValueError('limit must be a positive integer')
    return min(limit, 100)


def within_metres(queryset, field, geometry, metres):
    """Rows whose `field` is within `metres` of `geometry`, using PostGIS ST_DWithin.

    The geometry columns are SRID 4326 (degrees). Django's dwithin lookup on
    4326 geometry only accepts a numeric degree distance, not a D() object:
    `location__dwithin=(point, D(km=1))` raises ValueError, and converting
    kilometres to degrees is inaccurate (a degree of longitude shrinks with
    latitude, so a search would miss stations east or west of the point).

    Both the stored field and the search geometry are transformed to EPSG:32629
    (UTM zone 29N, metres) so dwithin can use a metre distance. Results are
    still annotated and ordered by Distance() on the original 4326 field, which
    Django computes on the spheroid (metres). For distances of a few kilometres
    in Dublin the planar and spheroid figures match the previous distance_lte
    results.
    """
    if metres < 0:
        raise ValueError('distance must be zero or greater')
    projected = geometry.clone()
    if projected.srid is None:
        projected.srid = 4326
    projected.transform(NEARBY_SRID)
    alias = f'{field}_utm'
    return queryset.annotate(**{alias: Transform(field, NEARBY_SRID)}).filter(
        **{f'{alias}__dwithin': (projected, D(m=metres))}
    ).annotate(distance=Distance(field, geometry)).order_by('distance')


# Greater Dublin. The NTA feed also includes buses outside this box.
DUBLIN_SOUTH, DUBLIN_WEST, DUBLIN_NORTH, DUBLIN_EAST = 53.20, -6.55, 53.63, -6.05
VEHICLE_URL = 'https://api.nationaltransport.ie/gtfsr/v2/Vehicles?format=json'


def parse_park(request):
    park_id = request.query_params.get('park_id')
    if not park_id:
        return None, Response(
            {'error': 'park_id is required'},
            status=status.HTTP_400_BAD_REQUEST,
        )
    return get_object_or_404(Park, pk=park_id), None


class StationViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Station.objects.all()
    serializer_class = StationSerializer
    pagination_class = None  # From Week 6 lab: return one GeoJSON FeatureCollection

    def get_queryset(self):
        queryset = Station.objects.all()
        min_bikes = self.request.query_params.get('min_bikes')
        if min_bikes:
            queryset = queryset.filter(available_bikes__gte=min_bikes)
        return queryset

    @action(detail=False, methods=['get'])
    def nearby(self, request):
        """Stations within distance km of a point. Default 1 km."""
        point, error = parse_point(request)
        if error:
            return error
        try:
            distance_km = float(request.query_params.get('distance', 1))
            limit = parse_limit(request)
            stations = within_metres(self.get_queryset(), 'location', point, distance_km * 1000)
            if limit is not None:
                stations = stations[:limit]
            return Response(self.get_serializer(stations, many=True).data)
        except (ValueError, TypeError):
            return Response(
                {'error': 'Invalid coordinates, distance or limit'},
                status=status.HTTP_400_BAD_REQUEST,
            )

    @action(detail=False, methods=['get'])
    def in_park(self, request):
        """Stations whose point is inside a park polygon (containment)."""
        park, error = parse_park(request)
        if error:
            return error
        stations = self.get_queryset().filter(location__within=park.area)
        return Response(self.get_serializer(stations, many=True).data)

    @action(detail=False, methods=['get'])
    def near_park(self, request):
        """Stations within distance metres of a park edge. Default 200 m.

        Dublin Bikes stations sit on streets, not inside parks, so this
        is the useful park query. in_park still shows containment.
        """
        park, error = parse_park(request)
        if error:
            return error
        try:
            distance_m = float(request.query_params.get('distance', 200))
        except (ValueError, TypeError):
            return Response(
                {'error': 'Invalid distance'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        stations = within_metres(self.get_queryset(), 'location', park.area, distance_m)
        return Response(self.get_serializer(stations, many=True).data)


class CycleLaneViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = CycleLane.objects.all()
    serializer_class = CycleLaneSerializer
    pagination_class = None

    @action(detail=False, methods=['get'])
    def through_park(self, request):
        """Lane segments that cross a park polygon (intersection)."""
        park, error = parse_park(request)
        if error:
            return error
        lanes = CycleLane.objects.filter(path__intersects=park.area)
        return Response(self.get_serializer(lanes, many=True).data)


class ParkViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Park.objects.all()
    serializer_class = ParkSerializer
    pagination_class = None


class BusRouteViewSet(viewsets.ReadOnlyModelViewSet):
    """Part 2. Bus routes as GeoJSON lines. near finds lines close to a click."""

    queryset = BusRoute.objects.all()
    serializer_class = BusRouteSerializer
    pagination_class = None

    @action(detail=False, methods=['get'])
    def near(self, request):
        point, error = parse_point(request)
        if error:
            return error
        try:
            distance_km = float(request.query_params.get('distance', 0.5))
            routes = within_metres(BusRoute.objects.all(), 'path', point, distance_km * 1000)
            return Response(self.get_serializer(routes, many=True).data)
        except (ValueError, TypeError):
            return Response(
                {'error': 'Invalid coordinates or distance'},
                status=status.HTTP_400_BAD_REQUEST,
            )


class BusStopViewSet(viewsets.ReadOnlyModelViewSet):
    """Part 2. Every Dublin Bus stop as a GeoJSON point."""

    queryset = BusStop.objects.all()
    serializer_class = BusStopSerializer
    pagination_class = None


def route_number(route_id):
    """NTA route ids look like 1_15A_c_a. The number is the second piece."""
    if not route_id:
        return ''
    parts = str(route_id).split('_')
    return parts[1] if len(parts) > 1 else parts[0]


def refresh_vehicles():
    """Download live buses at most once a minute. The NTA allows one call per key per minute."""
    latest = BusVehicle.objects.aggregate(latest=Max('updated_at'))['latest']
    if latest and timezone.now() - latest < timedelta(seconds=60):
        return
    key = os.environ.get('NTA_API_KEY', '')
    if not key:
        return
    response = requests.get(VEHICLE_URL, headers={'x-api-key': key}, timeout=20)
    response.raise_for_status()
    entities = response.json().get('entity', [])
    if entities and not any((entity.get('vehicle') or {}).get('trip') for entity in entities):
        return
    known = set(BusRoute.objects.values_list('short_name', flat=True))
    seen = []
    for entity in entities:
        vehicle = entity.get('vehicle') or {}
        position = vehicle.get('position') or {}
        lat, lon = position.get('latitude'), position.get('longitude')
        if lat is None or lon is None:
            continue
        if not (DUBLIN_SOUTH <= lat <= DUBLIN_NORTH and DUBLIN_WEST <= lon <= DUBLIN_EAST):
            continue
        trip = vehicle.get('trip') or {}
        number = route_number(trip.get('routeId') or trip.get('route_id'))
        if number not in known:
            continue
        vehicle_id = str(entity.get('id') or '')
        if not vehicle_id:
            continue
        stamp = vehicle.get('timestamp')
        recorded = datetime.fromtimestamp(int(stamp), tz=dt_timezone.utc) if stamp else timezone.now()
        BusVehicle.objects.update_or_create(
            vehicle_id=vehicle_id,
            defaults={
                'short_name': number[:20],
                'location': Point(float(lon), float(lat), srid=4326),
                'recorded_at': recorded,
            },
        )
        seen.append(vehicle_id)
    BusVehicle.objects.exclude(vehicle_id__in=seen).delete()


class BusVehicleViewSet(viewsets.ReadOnlyModelViewSet):
    """Part 2. Live Dublin Bus positions. nearby is buses within distance km of a click."""

    queryset = BusVehicle.objects.all()
    serializer_class = BusVehicleSerializer
    pagination_class = None

    def get_queryset(self):
        try:
            refresh_vehicles()
        except requests.RequestException:
            pass
        return BusVehicle.objects.all()

    @action(detail=False, methods=['get'])
    def nearby(self, request):
        point, error = parse_point(request)
        if error:
            return error
        try:
            distance_km = float(request.query_params.get('distance', 0.5))
            buses = within_metres(self.get_queryset(), 'location', point, distance_km * 1000)
            return Response(self.get_serializer(buses, many=True).data)
        except (ValueError, TypeError):
            return Response(
                {'error': 'Invalid coordinates or distance'},
                status=status.HTTP_400_BAD_REQUEST,
            )


class FavouriteStationViewSet(viewsets.ModelViewSet):
    queryset = FavouriteStation.objects.select_related('station')
    serializer_class = FavouriteStationSerializer


class SessionAuthentication401(SessionAuthentication):
    """Session login that answers 401 (not 403) to anonymous requests. CSRF is still enforced for logged-in writes."""

    def authenticate_header(self, request):
        return 'Session'


class MyFavouriteViewSet(mixins.ListModelMixin, mixins.CreateModelMixin, mixins.DestroyModelMixin, viewsets.GenericViewSet):
    """Part 3. The logged-in user's starred stations. List, add and remove. Nothing else, and never another user's rows."""

    serializer_class = UserFavouriteSerializer
    authentication_classes = [SessionAuthentication401]
    permission_classes = [IsAuthenticated]
    pagination_class = None
    filter_backends = []

    def get_queryset(self):
        return UserFavourite.objects.filter(user=self.request.user).select_related('station')

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)


@ensure_csrf_cookie
@api_view(['GET'])
@authentication_classes([SessionAuthentication401])
@permission_classes([AllowAny])
def me(request):
    """Part 3. Who is logged in. Always 200. Never cached, and it makes sure the CSRF cookie exists."""
    user = request.user
    response = Response({
        'authenticated': bool(user and user.is_authenticated),
        'username': user.get_username() if user and user.is_authenticated else '',
    })
    response['Cache-Control'] = 'no-store'
    return response
