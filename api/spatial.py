"""Part 4. Spatial helpers shared by the area search, geofence, bus stop and walking route endpoints.

Everything here pushes the geometry work into PostGIS through the GeoDjango ORM:
ST_Buffer (custom Buffer function below), ST_Transform, ST_Within, ST_Intersects,
and ST_DWithin. Python only validates the input before the query runs.
"""
import json
import math
import os
import re

import requests
from django.contrib.gis.db.models import GeometryField
from django.contrib.gis.db.models.functions import Transform
from django.contrib.gis.geos import GEOSException, GEOSGeometry, Point
from django.contrib.gis.measure import D
from django.db.models import FloatField, Func, Value

# UTM zone 29N. Ireland is in this zone, and the units are metres.
NEARBY_SRID = 32629

# Area search limits. Big enough for a neighbourhood or a 2 km corridor, small
# enough that one request cannot ask PostGIS for the whole country.
AREA_MAX_KM2 = 25
AREA_MAX_VERTICES = 1000
AREA_MAX_BUFFER_M = 2000
# Rough box around the island of Ireland. Anything outside is a mistake (or swapped lat/lng).
IRELAND_BOX = (-11.0, 51.2, -5.3, 55.5)  # west, south, east, north
AREA_TYPES = ('Polygon', 'MultiPolygon', 'Point', 'LineString')

# Walking route. routing.openstreetmap.de runs OSRM with a real foot profile and needs no key.
# (The router.project-osrm.org demo only has the car profile.) Override with OSRM_FOOT_URL in .env.
OSRM_FOOT_URL = os.environ.get('OSRM_FOOT_URL', 'https://routing.openstreetmap.de/routed-foot/route/v1/foot')
WALK_KMH = 5.0


class Buffer(Func):
    """PostGIS ST_Buffer(geometry, metres). GeoDjango has no Buffer function, so this adds one.

    Use it on geometry already transformed to NEARBY_SRID so the distance is metres,
    not degrees: Transform(Buffer(Transform(geom, 32629), 300), 4326).
    """

    function = 'ST_Buffer'

    def __init__(self, expression, metres, srid=NEARBY_SRID):
        super().__init__(
            expression,
            Value(float(metres), output_field=FloatField()),
            output_field=GeometryField(srid=srid),
        )


def geometry_value(geometry):
    """Wrap a GEOS geometry so it can be used inside ORM expressions (Transform, Buffer)."""
    return Value(geometry, output_field=GeometryField(srid=geometry.srid or 4326))


def buffered_area(geometry, metres):
    """ORM expression for `geometry` grown by `metres`, computed by PostGIS (ST_Buffer in UTM 29N).

    With metres == 0 the geometry is used as drawn. The result is back in SRID 4326,
    so ST_Within / ST_Intersects against the stored columns can still use their GIST indexes.
    """
    if not metres:
        return geometry_value(geometry)
    return Transform(Buffer(Transform(geometry_value(geometry), NEARBY_SRID), metres), 4326)


class AreaError(ValueError):
    """Bad area search input. The message is safe to show to the user (400)."""


def parse_area(payload):
    """Validate an area search body and return (geometry 4326, buffer metres, area m², outline 4326).

    The outline is the buffered shape built by GEOS for the size check. It is only
    returned to the browser to draw; the query itself buffers inside PostGIS.

    Accepts {"geometry": <GeoJSON geometry or Feature>, "buffer_m": <0..2000>}.
    Polygon and MultiPolygon can be used as drawn; Point (a circle) and LineString
    (a corridor) need a buffer. Raises AreaError for anything else.
    """
    if not isinstance(payload, dict):
        raise AreaError('Send a JSON object with a "geometry" member.')
    raw = payload.get('geometry')
    if isinstance(raw, dict) and raw.get('type') == 'Feature':
        raw = raw.get('geometry')
    if not isinstance(raw, dict) or raw.get('type') not in AREA_TYPES:
        raise AreaError('geometry must be a GeoJSON Polygon, MultiPolygon, Point or LineString.')

    try:
        buffer_m = float(payload.get('buffer_m') or 0)
    except (TypeError, ValueError):
        raise AreaError('buffer_m must be a number of metres.')
    if not math.isfinite(buffer_m) or buffer_m < 0 or buffer_m > AREA_MAX_BUFFER_M:
        raise AreaError(f'buffer_m must be between 0 and {AREA_MAX_BUFFER_M} metres.')
    if raw['type'] in ('Point', 'LineString') and buffer_m <= 0:
        raise AreaError('A point or line needs a buffer_m greater than 0 (a circle or a corridor).')

    try:
        geometry = GEOSGeometry(json.dumps(raw), srid=4326)
    except (GEOSException, ValueError, TypeError):
        raise AreaError('geometry is not valid GeoJSON.')
    if geometry.empty:
        raise AreaError('geometry is empty.')
    if geometry.num_coords > AREA_MAX_VERTICES:
        raise AreaError(f'geometry has too many points (max {AREA_MAX_VERTICES}).')
    west, south, east, north = geometry.extent
    box_w, box_s, box_e, box_n = IRELAND_BOX
    if west < box_w or east > box_e or south < box_s or north > box_n:
        raise AreaError('geometry must be in Ireland (GeoJSON order is [longitude, latitude]).')
    if not geometry.valid:
        raise AreaError(f'geometry is not a valid shape ({geometry.valid_reason}).')

    # Size check before the query: the same buffer GEOS would build, measured in metres.
    projected = geometry.transform(NEARBY_SRID, clone=True)
    if buffer_m:
        projected = projected.buffer(buffer_m)
    area_m2 = projected.area
    if area_m2 > AREA_MAX_KM2 * 1_000_000:
        raise AreaError(f'Area is {area_m2 / 1e6:.1f} km²; the limit is {AREA_MAX_KM2} km². Draw a smaller shape.')
    outline = projected.transform(4326, clone=True)
    return geometry, buffer_m, area_m2, outline


def index_friendly_box(geometry, metres):
    """Bounding polygon of `geometry` grown by `metres`, back in SRID 4326.

    Used as a `__bboverlaps` (PostGIS &&) prefilter before ST_DWithin on the
    transformed column: && runs on the raw 4326 column, so the GIST index can
    discard far-away rows before PostGIS transforms anything.
    """
    projected = geometry.transform(NEARBY_SRID, clone=True)
    box = projected.buffer(metres).envelope if metres else projected.envelope
    if box.geom_type == 'Point':  # a point with no distance
        box = projected.buffer(1).envelope
    box.transform(4326)
    return box


def route_numbers_near(point, metres=20):
    """Short names of bus routes whose line passes within `metres` of `point` (ST_DWithin in UTM 29N).

    The stop data has no stop-to-route table, so routes are matched spatially.
    Returned in natural order: 4, 15, 15A, 46A, 145.
    """
    from bikes.models import BusRoute

    utm = point.transform(NEARBY_SRID, clone=True)
    names = (
        BusRoute.objects.filter(path__bboverlaps=index_friendly_box(point, metres))
        .annotate(path_utm=Transform('path', NEARBY_SRID))
        .filter(path_utm__dwithin=(utm, D(m=metres)))
        .values_list('short_name', flat=True)
        .distinct()
    )

    return sorted(set(names), key=natural_route_key)


def natural_route_key(name):
    """Sort key so route numbers read 4, 15, 15A, 46A, 145 (not 145, 15, 15A, 4)."""
    match = re.match(r'(\d+)(.*)', name)
    return (int(match.group(1)), match.group(2)) if match else (10_000, name)


def osrm_walk(start, end, timeout=6):
    """Walking route from OSRM (foot profile). Returns dict or None if the service fails.

    Only the two coordinates are sent. Nothing is stored.
    """
    url = f'{OSRM_FOOT_URL}/{start.x:.6f},{start.y:.6f};{end.x:.6f},{end.y:.6f}'
    try:
        response = requests.get(url, params={'overview': 'full', 'geometries': 'geojson'}, timeout=timeout)
        response.raise_for_status()
        data = response.json()
    except (requests.RequestException, ValueError):
        return None
    routes = data.get('routes') or []
    if data.get('code') != 'Ok' or not routes:
        return None
    route = routes[0]
    distance_m = float(route.get('distance') or 0)
    geometry = route.get('geometry')
    if not geometry or geometry.get('type') != 'LineString':
        return None
    # The FOSSGIS foot profile already assumes about 5 km/h; recompute from distance so
    # the time is consistent with the fallback and does not depend on the server's profile.
    return {
        'source': 'osrm',
        'distance_m': round(distance_m),
        'duration_min': max(1, round(distance_m / (WALK_KMH * 1000 / 60))),
        'geometry': geometry,
    }


def straight_line_walk(start, end, distance_m):
    """Fallback when routing fails: a straight line and a 5 km/h estimate."""
    return {
        'source': 'straight_line',
        'distance_m': round(distance_m),
        'duration_min': max(1, round(distance_m / (WALK_KMH * 1000 / 60))),
        'geometry': {'type': 'LineString', 'coordinates': [[start.x, start.y], [end.x, end.y]]},
    }


# Live Dublin Bikes availability. JCDecaux publishes a public GBFS feed for Dublin (no key).
STATION_STATUS_URL = os.environ.get(
    'STATION_STATUS_URL', 'https://api.cyclocity.fr/contracts/dublin/gbfs/v2/station_status.json'
)
STATION_STATUS_TTL = 60  # seconds; the geofence polls, but the feed is only fetched once a minute
_station_status_fetched = [0.0]


def refresh_station_status(timeout=8):
    """Update Station.available_bikes from the live GBFS feed, at most once a minute.

    Returns True if the database was updated. Any network or format error is ignored,
    so the geofence keeps working on the last known numbers.
    """
    import time

    from bikes.models import Station

    if not STATION_STATUS_URL or time.monotonic() - _station_status_fetched[0] < STATION_STATUS_TTL:
        return False
    _station_status_fetched[0] = time.monotonic()
    try:
        response = requests.get(STATION_STATUS_URL, timeout=timeout)
        response.raise_for_status()
        rows = response.json()['data']['stations']
        live = {int(row['station_id']): int(row['num_bikes_available']) for row in rows}
    except (requests.RequestException, ValueError, KeyError, TypeError):
        return False
    changed = []
    for station in Station.objects.filter(station_id__in=live.keys()):
        bikes = max(0, live[station.station_id])
        if station.available_bikes != bikes:
            station.available_bikes = bikes
            changed.append(station)
    Station.objects.bulk_update(changed, ['available_bikes'])
    return True
