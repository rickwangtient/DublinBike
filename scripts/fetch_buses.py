"""Turn the Dublin Bus GTFS zip into two GeoJSON files.

Part 2. Run inside the web container:
    docker compose exec web python scripts/fetch_buses.py

The zip is the timetable from Transport for Ireland (NTA, CC BY 4.0).
We keep three files from it:

- stops.txt: each stop, a point
- routes.txt: the route number and name
- shapes.txt: the line the bus drives
- trips.txt: which line belongs to which route

stop_times.txt is the timetable. The map does not need it.

One route can have many trips. We keep every stop, and one line per
route: the longest line for that route.
"""
import csv
import io
import json
import zipfile
from pathlib import Path

import requests
from shapely.geometry import LineString, mapping

DATA_DIR = Path(__file__).resolve().parent.parent / 'data'
ZIP_PATH = DATA_DIR / 'GTFS_Dublin_Bus.zip'
ZIP_URL = 'https://www.transportforireland.ie/transitData/Data/GTFS_Dublin_Bus.zip'


def save(name, features):
    path = DATA_DIR / name
    path.write_text(json.dumps({'type': 'FeatureCollection', 'features': features}))
    print(f'  saved {len(features)} features to data/{name}')


def download_zip():
    if ZIP_PATH.exists():
        print(f'Using {ZIP_PATH.name}')
        return
    print('Downloading Dublin Bus GTFS')
    response = requests.get(ZIP_URL, timeout=180)
    response.raise_for_status()
    ZIP_PATH.write_bytes(response.content)


def open_csv(archive, name):
    raw = archive.open(name)
    return csv.DictReader(io.TextIOWrapper(raw, encoding='utf-8-sig'))


def fetch_stops(archive):
    print('Stops')
    features = []
    for row in open_csv(archive, 'stops.txt'):
        try:
            lat = float(row['stop_lat'])
            lon = float(row['stop_lon'])
        except (TypeError, ValueError):
            continue
        name = (row.get('stop_name') or '').strip()
        if not name:
            continue
        features.append({
            'type': 'Feature',
            'geometry': {'type': 'Point', 'coordinates': [lon, lat]},
            'properties': {
                'stop_id': row['stop_id'][:50],
                'name': name[:200],
            },
        })
    save('bus_stops.geojson', features)


def fetch_routes(archive):
    print('Routes')
    routes = {}
    for row in open_csv(archive, 'routes.txt'):
        number = (row.get('route_short_name') or row['route_id']).strip()
        routes[row['route_id']] = {
            'route_id': row['route_id'][:50],
            'short_name': number[:20],
            'name': (row.get('route_long_name') or number).strip()[:200],
        }

    shapes_for_route = {}
    for row in open_csv(archive, 'trips.txt'):
        shape_id = row.get('shape_id')
        if shape_id:
            shapes_for_route.setdefault(row['route_id'], set()).add(shape_id)

    route_for_shape = {}
    for route_id, shape_ids in shapes_for_route.items():
        for shape_id in shape_ids:
            route_for_shape.setdefault(shape_id, set()).add(route_id)

    points = {}
    for row in open_csv(archive, 'shapes.txt'):
        shape_id = row['shape_id']
        if shape_id not in route_for_shape:
            continue
        points.setdefault(shape_id, []).append((
            int(row['shape_pt_sequence']),
            float(row['shape_pt_lon']),
            float(row['shape_pt_lat']),
        ))

    best = {}
    for shape_id, shape_points in points.items():
        shape_points.sort()
        coords = [(lon, lat) for _, lon, lat in shape_points]
        if len(coords) < 2:
            continue
        line = LineString(coords)
        for route_id in route_for_shape[shape_id]:
            current = best.get(route_id)
            if current is None or line.length > current[0]:
                best[route_id] = (line.length, line)

    features = []
    for route_id, (_, line) in best.items():
        info = routes.get(route_id)
        if info is None:
            continue
        features.append({
            'type': 'Feature',
            'geometry': mapping(line),
            'properties': info,
        })
    features.sort(key=lambda feature: feature['properties']['short_name'])
    save('bus_routes.geojson', features)


def main():
    DATA_DIR.mkdir(exist_ok=True)
    download_zip()
    with zipfile.ZipFile(ZIP_PATH) as archive:
        fetch_stops(archive)
        fetch_routes(archive)


if __name__ == '__main__':
    main()
