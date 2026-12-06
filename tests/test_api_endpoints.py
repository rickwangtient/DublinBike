# Checks the Dublin Bike API. Run inside the web container:
#   docker compose exec web python tests/test_api_endpoints.py
#   or against the cloud copy: BASE=https://<ip>.sslip.io python tests/test_api_endpoints.py
import os
import sys

import requests

BASE = os.environ.get('BASE', 'http://localhost:8000').rstrip('/')
session = requests.Session()
failed = False


def check(name, ok, detail=''):
    global failed
    print(('ok  ' if ok else 'FAIL') + '  ' + name + (('  ' + detail) if detail else ''))
    if not ok:
        failed = True


def get_json(path):
    response = session.get(BASE + path, timeout=20)
    return response.status_code, response.json()


def features(path):
    status, data = get_json(path)
    count = len(data.get('features', [])) if isinstance(data, dict) else 0
    return status, data, count


def main():
    try:
        home = session.get(BASE + '/', timeout=5)
        check('map page', home.status_code == 200, f'HTTP {home.status_code}')
        check('phone page links the manifest', 'manifest.webmanifest' in home.text and 'viewport' in home.text)
    except requests.RequestException as error:
        check('map page', False, str(error))
        return 1

    status, data, count = features('/api/stations/')
    check('stations GeoJSON', status == 200 and data.get('type') == 'FeatureCollection' and count == 115, f'{count} features')
    if count:
        props = data['features'][0]['properties']
        check('station fields', {'name', 'available_bikes', 'bike_stands'} <= set(props))

    status, data, count = features('/api/lanes/')
    check('lanes GeoJSON', status == 200 and data.get('type') == 'FeatureCollection' and count > 1000, f'{count} features')

    status, data, count = features('/api/parks/')
    check('parks GeoJSON', status == 200 and data.get('type') == 'FeatureCollection' and count == 60, f'{count} features')
    parks = {feature['properties']['name']: feature['id'] for feature in data.get('features', [])}

    status, body = get_json('/api/stations/nearby/')
    check('nearby needs coordinates', status == 400 and 'lat' in body.get('error', ''))

    status, data, count = features('/api/stations/nearby/?lat=53.3547&lng=-6.2795&distance=0.8')
    distances = [feature['properties'].get('distance_m') for feature in data.get('features', [])]
    check('nearby Grangegorman', status == 200 and count > 0 and distances[0] == min(distances), f'{count} stations, closest {distances[0] if distances else "n/a"} m')
    limited = features('/api/stations/nearby/?lat=53.3547&lng=-6.2795&distance=0.8&limit=3')
    check('nearby limit', limited[0] == 200 and limited[2] == 3 and limited[2] <= count)
    bad = get_json('/api/stations/nearby/?lat=abc&lng=-6.26')
    check('nearby rejects bad coordinates', bad[0] == 400)

    green = parks.get("St Stephen's Green")
    phoenix = parks.get('Phoenix Park')
    check('park names found', green is not None and phoenix is not None)

    if green:
        status, data, count = features(f'/api/stations/in_park/?park_id={green}')
        check('stations inside a park', status == 200 and data.get('type') == 'FeatureCollection', f'{count} stations')
        status, data, count = features(f'/api/stations/near_park/?park_id={green}&distance=200')
        check('stations near a park', status == 200 and count > 0, f'{count} stations')

    if phoenix:
        status, data, count = features(f'/api/lanes/through_park/?park_id={phoenix}')
        check('lanes crossing a park', status == 200 and count > 0, f'{count} lanes')

    status, missing = get_json('/api/stations/near_park/')
    check('park search needs an id', status == 400)

    stations_status, stations = get_json('/api/stations/')
    station_id = stations['features'][0]['id']
    created = session.post(
        BASE + '/api/favourites/',
        json={'station': station_id, 'nickname': 'Test stop', 'notes': 'api check'},
        timeout=20,
    )
    check('create favourite', created.status_code == 201, f'HTTP {created.status_code}')
    if created.status_code == 201:
        favourite_id = created.json()['id']
        updated = session.put(
            f'{BASE}/api/favourites/{favourite_id}/',
            json={'station': station_id, 'nickname': 'Updated stop', 'notes': ''},
            timeout=20,
        )
        check('update favourite', updated.status_code == 200 and updated.json()['nickname'] == 'Updated stop')
        deleted = session.delete(f'{BASE}/api/favourites/{favourite_id}/', timeout=20)
        check('delete favourite', deleted.status_code == 204, f'HTTP {deleted.status_code}')

    manifest = session.get(BASE + '/manifest.webmanifest', timeout=20)
    check('install manifest', manifest.status_code == 200 and manifest.json().get('display') == 'standalone')
    worker = session.get(BASE + '/sw.js', timeout=20)
    check('service worker', worker.status_code == 200 and 'dublin-bike-v7' in worker.text)

    # Part 3. The map is public. Per-user favourites need a login.
    check('my favourites need a login (401)', session.get(BASE + '/api/my-favourites/', timeout=20).status_code == 401)
    me_status, me_body = get_json('/api/me/')
    check('anonymous /api/me/', me_status == 200 and me_body.get('authenticated') is False)
    for page in ('/accounts/login/', '/accounts/register/'):
        check(f'{page} loads', session.get(BASE + page, timeout=20).status_code == 200)

    status, data, count = features('/api/bus-vehicles/')
    check('live buses GeoJSON', status == 200 and data.get('type') == 'FeatureCollection', f'{count} buses')
    if count:
        props = data['features'][0]['properties']
        check('live bus fields', 'short_name' in props and 'vehicle_id' in props)
    status, body = get_json('/api/bus-vehicles/nearby/')
    check('live buses need coordinates', status == 400 and 'lat' in body.get('error', ''))

    # Part 4. Bus stops in location search, bike alerts, draw an area, walking route, self-hosted Leaflet.
    status, data = get_json('/api/bus-stops/nearby/?lat=53.3498&lng=-6.2603&distance=0.5')
    stops = data.get('features', []) if status == 200 else []
    check('bus stops near O\'Connell St', status == 200 and 0 < len(stops) <= 5 and 'routes' in stops[0]['properties'],
          f"{len(stops)} stops, first {stops[0]['properties']['name']} {stops[0]['properties']['routes'][:5]}" if stops else '')
    status, data = get_json('/api/stations/geofence/?lat=53.3498&lng=-6.2603&radius=500&threshold=3')
    check('bike alerts geofence', status == 200 and 'low' in data and len(data.get('stations', [])) > 0,
          f"{len(data.get('stations', []))} stations, {len(data.get('low', []))} low, live={data.get('live')}")
    check('geofence bad radius is 400', get_json('/api/stations/geofence/?lat=53.35&lng=-6.26&radius=1')[0] == 400)
    circle = {'geometry': {'type': 'Point', 'coordinates': [-6.2603, 53.3498]}, 'buffer_m': 500}
    area = session.post(BASE + '/api/area-search/', json=circle, timeout=30)
    counts = area.json().get('counts', {}) if area.status_code == 200 else {}
    check('area search (500 m circle)', area.status_code == 200 and counts.get('stations', 0) > 0, str(counts))
    bad = session.post(BASE + '/api/area-search/', json={'geometry': {'type': 'Point', 'coordinates': [53.35, -6.26]}, 'buffer_m': 100}, timeout=30)
    check('area search bad geometry is 400', bad.status_code == 400, bad.json().get('error', ''))
    status, stations_now = get_json('/api/stations/nearby/?lat=53.3498&lng=-6.2603&limit=1')
    station_id = stations_now['features'][0]['id'] if status == 200 and stations_now.get('features') else None
    if station_id:
        status, route = get_json(f'/api/route/?lat=53.3470&lng=-6.2600&station={station_id}')
        check('walking route', status == 200 and route.get('source') in ('osrm', 'straight_line') and route.get('duration_min', 0) >= 1,
              f"{route.get('source')} {route.get('distance_m')} m {route.get('duration_min')} min")
    for asset in ('/static/vendor/leaflet/leaflet.js', '/static/vendor/geoman/leaflet-geoman.min.js',
                  '/static/vendor/markercluster/leaflet.markercluster.js', '/static/vendor/bootstrap/bootstrap.min.css', '/static/js/map-tools.js'):
        check(f'{asset} served', session.get(BASE + asset, timeout=20).status_code == 200)

    # Part 5. Live numbers, PostGIS hexagon heatmap, busiest times, self-hosted insights script.
    status, data = get_json('/api/stations/heatmap/?cell=300')
    cells = data.get('features', []) if status == 200 else []
    check('hexagon heatmap', status == 200 and len(cells) > 0 and 'share' in cells[0]['properties'],
          f"{len(cells)} hexagons, {sum(c['properties']['stations'] for c in cells)} stations, updated {data.get('updated_at')}")
    check('heatmap bad cell is 400', get_json('/api/stations/heatmap/?cell=5')[0] == 400)
    status, data = get_json('/api/stations/busiest/')
    check('city busiest times', status == 200 and len(data.get('hours', [])) == 24,
          f"since {data.get('collecting_since')}, {data.get('runs')} runs, {data.get('hours_with_data')} hours")
    if station_id:
        status, data = get_json(f'/api/stations/{station_id}/busiest/')
        check('station busiest times', status == 200 and data.get('scope') == 'station' and len(data.get('hours', [])) == 24)
    status, data = get_json('/api/stations/')
    props = data['features'][0]['properties'] if status == 200 and data.get('features') else {}
    check('stations carry live stands', 'available_stands' in props and 'live_updated_at' in props, str(props.get('live_updated_at')))
    check('/static/js/insights.js served', session.get(BASE + '/static/js/insights.js', timeout=20).status_code == 200)

    print('FAILED' if failed else 'All checks passed')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
