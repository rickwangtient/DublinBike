"""Part 5. Bike availability analytics: a PostGIS hexagon heatmap and busiest-times by hour of day."""
import json
from datetime import timedelta
from zoneinfo import ZoneInfo

from django.db import connection
from django.db.models import Avg, Count, Max, Min, Sum
from django.db.models.functions import ExtractHour

from bikes.models import Station

from .spatial import NEARBY_SRID

DUBLIN = ZoneInfo('Europe/Dublin')


def hex_heatmap(cell_m):
    """Hexagons (edge `cell_m` metres) covering the stations, with summed availability per hexagon.

    PostGIS does all of it in one query: ST_Transform to UTM 29N (metres), ST_HexagonGrid over
    the stations' extent, ST_Intersects to put each station in its hexagon, GROUP BY to sum,
    then ST_Transform back to 4326 and ST_AsGeoJSON. ST_HexagonGrid is a set-returning function,
    which the GeoDjango ORM cannot express, so this is one parameterised SQL statement.
    Free stands use the live docks figure when the feed gave one, otherwise stands minus bikes.
    """
    table = Station._meta.db_table
    sql = f'''
        WITH pts AS (
            SELECT id, available_bikes AS bikes, bike_stands AS total,
                   COALESCE(available_stands, GREATEST(bike_stands - available_bikes, 0)) AS free,
                   ST_Transform(location, %(srid)s) AS g
            FROM {table}
        ),
        grid AS (
            SELECT h.geom, h.i, h.j
            FROM ST_HexagonGrid(%(cell)s, (SELECT ST_SetSRID(ST_Extent(g)::geometry, %(srid)s) FROM pts)) AS h
        )
        SELECT ST_AsGeoJSON(ST_Transform(grid.geom, 4326), 6), COUNT(pts.id), SUM(pts.bikes), SUM(pts.free), SUM(pts.total)
        FROM grid JOIN pts ON ST_Intersects(grid.geom, pts.g)
        GROUP BY grid.i, grid.j, grid.geom
    '''
    with connection.cursor() as cursor:
        cursor.execute(sql, {'srid': NEARBY_SRID, 'cell': float(cell_m)})
        rows = cursor.fetchall()
    features = []
    for geom, stations, bikes, free, total in rows:
        bikes, free = int(bikes or 0), int(free or 0)
        features.append({
            'type': 'Feature',
            'geometry': json.loads(geom),
            'properties': {
                'stations': stations, 'bikes': bikes, 'free_stands': free, 'stands': int(total or 0),
                'share': round(bikes / (bikes + free), 3) if bikes + free else None,
            },
        })
    latest = Station.objects.aggregate(latest=Max('live_updated_at'))['latest']
    return {
        'type': 'FeatureCollection', 'cell_m': cell_m, 'features': features,
        'updated_at': latest.isoformat() if latest else None,
    }


def _summary(hours, snapshots):
    """Shared fields: when collecting started, how much history, and the busiest / quietest hours."""
    span = snapshots.aggregate(first=Min('taken_at'), last=Max('taken_at'), runs=Count('taken_at', distinct=True))
    filled = [h for h in hours if h['avg_bikes'] is not None]
    first, last = span['first'], span['last']
    return {
        'timezone': 'Europe/Dublin',
        'collecting_since': first.astimezone(DUBLIN).isoformat() if first else None,
        'last_snapshot': last.astimezone(DUBLIN).isoformat() if last else None,
        'runs': span['runs'],
        'days': round((last - first) / timedelta(days=1), 2) if first and last else 0,
        'hours_with_data': len(filled),
        # "Busiest" = fewest bikes left (most in use). Only meaningful once several hours are recorded.
        'busiest_hour': min(filled, key=lambda h: h['avg_bikes'])['hour'] if len(filled) >= 3 else None,
        'quietest_hour': max(filled, key=lambda h: h['avg_bikes'])['hour'] if len(filled) >= 3 else None,
        'hours': hours,
    }


def busiest_by_hour(snapshots, per_station):
    """Average availability for each hour of the day (0-23, Dublin time).

    per_station=True: average bikes / free stands at one station (snapshots already filtered).
    per_station=False: city-wide; first SUM every station in one recording run (same taken_at),
    then average those run totals per hour.
    """
    hours = {h: {'hour': h, 'avg_bikes': None, 'avg_stands': None, 'samples': 0} for h in range(24)}
    if per_station:
        rows = (snapshots.annotate(hour=ExtractHour('taken_at', tzinfo=DUBLIN))
                .values('hour').annotate(bikes=Avg('bikes'), stands=Avg('stands'), n=Count('id')))
        for row in rows:
            hours[row['hour']].update(avg_bikes=round(row['bikes'], 1), avg_stands=round(row['stands'], 1), samples=row['n'])
    else:
        totals = snapshots.values('taken_at').annotate(bikes=Sum('bikes'), stands=Sum('stands')).order_by()
        sums = {}
        for row in totals:
            hour = row['taken_at'].astimezone(DUBLIN).hour
            b, s, n = sums.get(hour, (0, 0, 0))
            sums[hour] = (b + row['bikes'], s + row['stands'], n + 1)
        for hour, (b, s, n) in sums.items():
            hours[hour].update(avg_bikes=round(b / n, 1), avg_stands=round(s / n, 1), samples=n)
    return {'scope': 'station' if per_station else 'city', **_summary(list(hours.values()), snapshots)}
