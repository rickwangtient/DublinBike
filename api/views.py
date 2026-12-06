# Based on Week 6 lab (api/views.py). nearby is the Week 6 proximity search.
import json
import os
from datetime import datetime, timedelta, timezone as dt_timezone

import requests
from django.contrib.gis.db.models.functions import Distance, Transform
from django.contrib.gis.geos import Point
from django.contrib.gis.measure import D
from django.db.models import Count, Max, Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.views.decorators.csrf import ensure_csrf_cookie
from rest_framework import mixins, status, viewsets
from rest_framework.authentication import SessionAuthentication
from rest_framework.decorators import action, api_view, authentication_classes, permission_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from bikes.models import BusRoute, BusStop, BusVehicle, CycleLane, FavouriteStation, Park, Station, StationSnapshot, UserFavourite
from .trends import busiest_by_hour, hex_heatmap
from .spatial import (
    NEARBY_SRID,
    AreaError,
    buffered_area,
    index_friendly_box,
    natural_route_key,
    osrm_walk,
    parse_area,
    refresh_station_status,
    route_numbers_near,
    straight_line_walk,
)
from .serializers import (
    BusRouteSerializer,
    BusStopNearbySerializer,
    BusStopSerializer,
    BusVehicleSerializer,
    CycleLaneSerializer,
    FavouriteStationSerializer,
    UserFavouriteSerializer,
    ParkSerializer,
    StationSerializer,
)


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
    # Part 4: && (bboverlaps) on the raw 4326 column first. That uses the GIST index,
    # so PostGIS only transforms the rows inside the search box, not the whole table.
    queryset = queryset.filter(**{f'{field}__bboverlaps': index_friendly_box(geometry, metres)})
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


    @action(detail=False, methods=['get'])
    def geofence(self, request):
        """Part 4. Bike alerts. Stations inside a radius of the user, with live bikes and alert flags.

        ?lat=&lng= the watched position (GPS or a picked point). Required.
        ?radius= metres to watch (default 500, 50 to 3000), found with ST_DWithin.
        ?threshold= a station is "low" when it has fewer bikes than this (default 3).
        ?zone= metres around a station that count as "at the station" (default 40, 10 to 200).
        ?ids= optional comma-separated station ids the user starred, flagged as favourite.

        Bike numbers are refreshed from the public Dublin Bikes GBFS feed at most once a minute.
        The position is only used for this query; it is not stored or logged.
        """
        point, error = parse_point(request)
        if error:
            return error
        try:
            radius = float(request.query_params.get('radius', 500))
            threshold = int(request.query_params.get('threshold', 3))
            zone = float(request.query_params.get('zone', 40))
            raw_ids = request.query_params.get('ids', '')
            ids = {int(part) for part in raw_ids.split(',') if part.strip()} if raw_ids else set()
            if not (50 <= radius <= 3000 and 0 <= threshold <= 40 and 10 <= zone <= 200 and len(ids) <= 100):
                raise ValueError('out of range')
        except (ValueError, TypeError):
            return Response(
                {'error': 'radius must be 50-3000 m, threshold 0-40, zone 10-200 m, ids a list of numbers'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        live = refresh_station_status()
        stations = within_metres(Station.objects.all(), 'location', point, radius)[:50]
        rows = []
        for station in stations:
            distance_m = round(station.distance.m)
            rows.append({
                'id': station.id,
                'name': station.name,
                'available_bikes': station.available_bikes,
                'bike_stands': station.bike_stands,
                'distance_m': distance_m,
                'lat': station.location.y,
                'lng': station.location.x,
                'favourite': station.id in ids,
                'low': station.available_bikes < threshold,
                'in_zone': distance_m <= zone,
            })
        response = Response({
            'radius_m': radius,
            'threshold': threshold,
            'zone_m': zone,
            'live': live,
            'stations': rows,
            'in_zone': [row['id'] for row in rows if row['in_zone']],
            'low': [row['id'] for row in rows if row['low']],
        })
        response['Cache-Control'] = 'no-store'
        return response


    @action(detail=False, methods=['get'])
    def heatmap(self, request):
        """Part 5. Current bike availability aggregated into hexagons by PostGIS (ST_HexagonGrid).

        ?cell= hexagon size in metres (edge length, 150 to 1500, default 300). Each feature is one
        hexagon with stations, bikes, free_stands, stands and share (bikes / (bikes + free stands)).
        """
        try:
            cell = float(request.query_params.get('cell', 300))
            if not 150 <= cell <= 1500:
                raise ValueError
        except (TypeError, ValueError):
            return Response({'error': 'cell must be 150-1500 metres'}, status=status.HTTP_400_BAD_REQUEST)
        response = Response(hex_heatmap(cell))
        response['Cache-Control'] = 'no-cache'
        return response

    @action(detail=True, methods=['get'])
    def busiest(self, request, pk=None):
        """Part 5. Average bikes and free stands at this station by hour of day (Europe/Dublin), from snapshots."""
        station = get_object_or_404(Station, pk=pk)
        data = busiest_by_hour(StationSnapshot.objects.filter(station=station), per_station=True)
        data['station'] = {'id': station.id, 'name': station.name, 'bike_stands': station.bike_stands}
        return Response(data)

    @action(detail=False, methods=['get'], url_path='busiest')
    def city_busiest(self, request):
        """Part 5. City-wide total bikes available by hour of day, averaged over the recorded days."""
        return Response(busiest_by_hour(StationSnapshot.objects.all(), per_station=False))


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
    """Part 2. Every Dublin Bus stop as a GeoJSON point.

    Part 4 adds nearby and near_park, used by every location search on the map
    (map tap, nearest to me, park search) to list bus stops next to the bike stations.
    """

    queryset = BusStop.objects.all()
    serializer_class = BusStopSerializer
    pagination_class = None

    @action(detail=False, methods=['get'])
    def nearby(self, request):
        """Stops within distance km of a point (ST_DWithin), nearest first, with the routes that pass each one.

        ?lat=&lng= required. ?distance= km (default 0.5, max 5). ?limit= (default 5, max 100).
        """
        point, error = parse_point(request)
        if error:
            return error
        try:
            distance_km = float(request.query_params.get('distance', 0.5))
            if not 0 <= distance_km <= 5:
                raise ValueError('distance out of range')
            limit = parse_limit(request) or 5
            stops = within_metres(BusStop.objects.all(), 'location', point, distance_km * 1000)[:limit]
        except (ValueError, TypeError):
            return Response({'error': 'Invalid coordinates, distance or limit'}, status=status.HTTP_400_BAD_REQUEST)
        return Response(BusStopNearbySerializer(stops, many=True).data)

    @action(detail=False, methods=['get'])
    def near_park(self, request):
        """Stops within distance metres of a park's edge (ST_DWithin on the polygon). Default 200 m, limit 5."""
        park, error = parse_park(request)
        if error:
            return error
        try:
            distance_m = float(request.query_params.get('distance', 200))
            if not 0 <= distance_m <= 5000:
                raise ValueError('distance out of range')
            limit = parse_limit(request) or 5
        except (ValueError, TypeError):
            return Response({'error': 'Invalid distance or limit'}, status=status.HTTP_400_BAD_REQUEST)
        stops = within_metres(BusStop.objects.all(), 'location', park.area, distance_m)[:limit]
        return Response(BusStopNearbySerializer(stops, many=True).data)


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


@api_view(['POST'])
@authentication_classes([])
@permission_classes([AllowAny])
def area_search(request):
    """Part 4. Draw an area. Everything inside a drawn polygon, circle or corridor.

    POST {"geometry": <GeoJSON Polygon | MultiPolygon | Point | LineString>, "buffer_m": 0..2000}
    - Point + buffer_m is a circle, LineString + buffer_m a corridor, Polygon + buffer_m a grown polygon.
    - The buffer is PostGIS ST_Buffer in UTM 29N metres: ST_Transform(ST_Buffer(ST_Transform(g, 32629), m), 4326).
    - Stations and bus stops: ST_Within the area. Parks and bus routes: ST_Intersects.
    - area_m2 is the buffered shape's area in UTM 29N metres, measured by GEOS in parse_area (also used for the size limit).
    Anonymous and CSRF-free on purpose (read only, nothing is saved). Bad input is a 400 with a message.
    """
    try:
        geometry, buffer_m, area_m2, outline = parse_area(request.data)
    except AreaError as exc:
        return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)

    area = buffered_area(geometry, buffer_m)
    stations = Station.objects.filter(location__within=area).order_by('-available_bikes', 'name')
    totals = stations.aggregate(count=Count('id'), bikes=Sum('available_bikes'), stands=Sum('bike_stands'))
    stops = BusStop.objects.filter(location__within=area).order_by('name')
    parks = Park.objects.filter(area__intersects=area).order_by('name')
    routes = BusRoute.objects.filter(path__intersects=area)

    bikes = totals['bikes'] or 0
    stands = totals['stands'] or 0
    return Response({
        'buffer_m': buffer_m,
        'area_m2': round(area_m2),
        'area': json.loads(outline.geojson),  # the buffered shape, so the map outlines what was searched
        'counts': {
            'stations': totals['count'],
            'bikes': bikes,
            'stands': stands,
            'free_stands': max(0, stands - bikes),
            'bus_stops': stops.count(),
            'bus_routes': routes.values('short_name').distinct().count(),
            'parks': parks.count(),
        },
        'stations': StationSerializer(stations[:200], many=True).data,
        'bus_stops': BusStopSerializer(stops[:300], many=True).data,
        'parks': [{'id': park.id, 'name': park.name} for park in parks[:50]],
        'bus_routes': sorted(set(routes.values_list('short_name', flat=True)), key=natural_route_key)[:60],
    })


@api_view(['GET'])
@authentication_classes([])
@permission_classes([AllowAny])
def walking_route(request):
    """Part 4. Walking route and time from a point to a station.

    ?lat=&lng= start (required). ?station= station id, or ?to_lat=&to_lng= any end point.
    Uses OSRM's foot profile (routing.openstreetmap.de, no key). If that fails or times out,
    falls back to a straight line, with the distance from PostGIS ST_Distance on the spheroid
    and a 5 km/h walking estimate. "source" says which one was used.
    """
    start, error = parse_point(request)
    if error:
        return error
    station = None
    station_id = request.query_params.get('station')
    if station_id:
        if not station_id.isdigit():
            return Response({'error': 'station must be a station id'}, status=status.HTTP_400_BAD_REQUEST)
        station = get_object_or_404(Station.objects.annotate(distance=Distance('location', start)), pk=station_id)
        end, straight = station.location, station.distance.m
    else:
        try:
            end = Point(float(request.query_params['to_lng']), float(request.query_params['to_lat']), srid=4326)
        except (KeyError, ValueError, TypeError):
            return Response({'error': 'Give station= or to_lat= and to_lng='}, status=status.HTTP_400_BAD_REQUEST)
        if not (-90 <= end.y <= 90 and -180 <= end.x <= 180):
            return Response({'error': 'Invalid end point'}, status=status.HTTP_400_BAD_REQUEST)
        # Planar distance in UTM 29N metres (no station row to annotate here).
        straight = start.transform(NEARBY_SRID, clone=True).distance(end.transform(NEARBY_SRID, clone=True))
    if straight > 20000:
        return Response({'error': 'That is more than 20 km away. Walking routes are for nearby stations.'},
                        status=status.HTTP_400_BAD_REQUEST)
    result = osrm_walk(start, end) or straight_line_walk(start, end, straight)
    result['straight_line_m'] = round(straight)
    if station:
        result['station'] = {
            'id': station.id, 'name': station.name,
            'available_bikes': station.available_bikes, 'bike_stands': station.bike_stands,
        }
    response = Response(result)
    response['Cache-Control'] = 'no-store'
    return response
