# Part 4 tests: area search, bike alerts (geofence), bus stops in location search, walking route.
# Run: docker compose exec web python manage.py test api
# External services (GBFS live bikes, OSRM routing) are mocked, so the tests never touch the network.
from unittest import mock

import requests
from django.contrib.gis.geos import LineString, MultiPolygon, Point, Polygon
from django.test import TestCase

from bikes.models import BusRoute, BusStop, Park, Station

# Points around O'Connell Bridge. 0.001 degrees of latitude is about 111 m; of longitude about 66 m here.
CENTRE = (-6.2600, 53.3470)


def square(lng, lat, half):
    """A closed square GeoJSON polygon centred on lng/lat, `half` degrees each side."""
    return {'type': 'Polygon', 'coordinates': [[
        [lng - half, lat - half], [lng + half, lat - half], [lng + half, lat + half], [lng - half, lat + half], [lng - half, lat - half],
    ]]}


class SpatialFixture(TestCase):
    """Two stations, three stops, one park and two routes near the centre, plus far-away rows."""

    @classmethod
    def setUpTestData(cls):
        lng, lat = CENTRE
        cls.near = Station.objects.create(station_id=1, name='Near Dock', bike_stands=20, available_bikes=2,
                                          location=Point(lng, lat + 0.0002, srid=4326))      # ~22 m north
        cls.mid = Station.objects.create(station_id=2, name='Mid Dock', bike_stands=30, available_bikes=12,
                                         location=Point(lng, lat + 0.0030, srid=4326))     # ~330 m north
        cls.far = Station.objects.create(station_id=3, name='Far Dock', bike_stands=10, available_bikes=0,
                                         location=Point(lng, lat + 0.0200, srid=4326))     # ~2.2 km north
        cls.stop_a = BusStop.objects.create(stop_id='A', name='Stop A', location=Point(lng + 0.0005, lat, srid=4326))   # ~33 m east
        cls.stop_b = BusStop.objects.create(stop_id='B', name='Stop B', location=Point(lng + 0.0040, lat, srid=4326))   # ~265 m east
        cls.stop_far = BusStop.objects.create(stop_id='C', name='Stop Far', location=Point(lng + 0.0300, lat, srid=4326))
        # Route 15 runs along the stops' street; route 46A is 500 m south.
        BusRoute.objects.create(route_id='r15', short_name='15', name='Fifteen',
                                path=LineString((lng - 0.01, lat), (lng + 0.01, lat), srid=4326))
        BusRoute.objects.create(route_id='r46a', short_name='46A', name='Forty six A',
                                path=LineString((lng - 0.01, lat - 0.0045), (lng + 0.01, lat - 0.0045), srid=4326))
        ring = Polygon(((lng - 0.001, lat - 0.002), (lng + 0.001, lat - 0.002), (lng + 0.001, lat - 0.001),
                        (lng - 0.001, lat - 0.001), (lng - 0.001, lat - 0.002)), srid=4326)
        cls.park = Park.objects.create(name='Little Park', area=MultiPolygon(ring, srid=4326))


class AreaSearchTests(SpatialFixture):
    URL = '/api/area-search/'

    def post(self, body):
        return self.client.post(self.URL, body, content_type='application/json')

    def test_polygon_counts_stations_bikes_stops_parks(self):
        lng, lat = CENTRE
        response = self.post({'geometry': square(lng, lat, 0.0035)})   # ~460 x 780 m box
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data['counts']['stations'], 2)
        self.assertEqual(data['counts']['bikes'], 14)
        self.assertEqual(data['counts']['stands'], 50)
        self.assertEqual(data['counts']['free_stands'], 36)
        self.assertEqual(data['counts']['bus_stops'], 1)          # Stop B is 265 m east, outside a 230 m half-width
        self.assertEqual(data['counts']['parks'], 1)
        self.assertEqual(data['counts']['bus_routes'], 1)
        self.assertEqual(data['bus_routes'], ['15'])
        # Stations are sorted by bikes, most first.
        self.assertEqual([f['properties']['name'] for f in data['stations']['features']], ['Mid Dock', 'Near Dock'])
        self.assertEqual(data['parks'], [{'id': self.park.id, 'name': 'Little Park'}])

    def test_point_with_buffer_is_a_circle_in_metres(self):
        lng, lat = CENTRE
        small = self.post({'geometry': {'type': 'Point', 'coordinates': [lng, lat]}, 'buffer_m': 100}).json()
        self.assertEqual(small['counts']['stations'], 1)           # only Near Dock (22 m)
        self.assertEqual(small['counts']['bus_stops'], 1)          # only Stop A (33 m)
        self.assertAlmostEqual(small['area_m2'], 31416, delta=600) # pi * 100² from ST_Buffer's polygon
        big = self.post({'geometry': {'type': 'Point', 'coordinates': [lng, lat]}, 'buffer_m': 400}).json()
        self.assertEqual(big['counts']['stations'], 2)
        self.assertEqual(big['counts']['bus_stops'], 2)
        self.assertEqual(big['area']['type'], 'Polygon')

    def test_line_corridor_and_polygon_buffer(self):
        lng, lat = CENTRE
        corridor = {'type': 'LineString', 'coordinates': [[lng - 0.002, lat], [lng + 0.006, lat]]}
        data = self.post({'geometry': corridor, 'buffer_m': 50}).json()
        self.assertEqual(data['counts']['bus_stops'], 2)           # both stops sit on the line
        self.assertEqual(data['counts']['stations'], 1)            # Near Dock is 22 m off it
        tiny = square(lng + 0.0005, lat, 0.0001)                   # 13 m box around Stop A only
        self.assertEqual(self.post({'geometry': tiny})['Content-Type'], 'application/json')
        self.assertEqual(self.post({'geometry': tiny}).json()['counts']['stations'], 0)
        self.assertEqual(self.post({'geometry': tiny, 'buffer_m': 60}).json()['counts']['stations'], 1)

    def test_feature_wrapper_is_accepted(self):
        lng, lat = CENTRE
        body = {'geometry': {'type': 'Feature', 'properties': {}, 'geometry': square(lng, lat, 0.001)}}
        self.assertEqual(self.post(body).status_code, 200)

    def test_bad_input_is_400_with_a_message(self):
        lng, lat = CENTRE
        bowtie = {'type': 'Polygon', 'coordinates': [[[lng, lat], [lng + 0.01, lat + 0.01], [lng + 0.01, lat], [lng, lat + 0.01], [lng, lat]]]}
        cases = [
            {},                                                                  # no geometry
            {'geometry': 'POLYGON'},                                             # not GeoJSON
            {'geometry': {'type': 'GeometryCollection', 'geometries': []}},      # wrong type
            {'geometry': {'type': 'Polygon', 'coordinates': [[[0, 0], [1, 1]]]}},  # not a closed ring
            {'geometry': {'type': 'Point', 'coordinates': [lng, lat]}},          # point needs a buffer
            {'geometry': {'type': 'Point', 'coordinates': [lat, lng]}, 'buffer_m': 100},  # lat/lng swapped
            {'geometry': square(lng, lat, 0.001), 'buffer_m': -5},
            {'geometry': square(lng, lat, 0.001), 'buffer_m': 5000},
            {'geometry': square(lng, lat, 0.001), 'buffer_m': 'lots'},
            {'geometry': bowtie},                                                # self-intersecting
            {'geometry': square(lng, lat, 0.05)},                                # ~37 km², over the 25 km² limit
        ]
        for body in cases:
            with self.subTest(body=body):
                response = self.post(body)
                self.assertEqual(response.status_code, 400)
                self.assertIn('error', response.json())

    def test_too_many_vertices_is_400(self):
        lng, lat = CENTRE
        ring = [[lng + 0.001 * (i % 2), lat + 0.000001 * i] for i in range(1100)] + [[lng, lat]]
        self.assertEqual(self.post({'geometry': {'type': 'Polygon', 'coordinates': [ring]}}).status_code, 400)

    def test_get_not_allowed_and_no_csrf_needed(self):
        self.assertEqual(self.client.get(self.URL).status_code, 405)
        from django.test import Client
        strict = Client(enforce_csrf_checks=True)
        lng, lat = CENTRE
        response = strict.post(self.URL, {'geometry': square(lng, lat, 0.001)}, content_type='application/json')
        self.assertEqual(response.status_code, 200)


@mock.patch('api.views.refresh_station_status', return_value=False)
class GeofenceTests(SpatialFixture):
    URL = '/api/stations/geofence/'

    def get(self, **params):
        lng, lat = CENTRE
        query = {'lat': lat, 'lng': lng, **params}
        return self.client.get(self.URL, query)

    def test_stations_inside_radius_with_flags(self, _refresh):
        data = self.get(radius=500, threshold=3).json()
        self.assertEqual([s['name'] for s in data['stations']], ['Near Dock', 'Mid Dock'])   # nearest first
        self.assertEqual(data['low'], [self.near.id])            # 2 bikes < 3
        self.assertEqual(data['in_zone'], [self.near.id])        # 22 m < 40 m zone
        self.assertNotIn(self.far.id, [s['id'] for s in data['stations']])

    def test_radius_threshold_zone_and_favourites(self, _refresh):
        data = self.get(radius=100, threshold=1, zone=10, ids=f'{self.near.id},999').json()
        self.assertEqual([s['id'] for s in data['stations']], [self.near.id])
        self.assertEqual(data['low'], [])                        # 2 bikes is not under 1
        self.assertEqual(data['in_zone'], [])                    # 22 m is outside a 10 m zone
        self.assertTrue(data['stations'][0]['favourite'])

    def test_never_cached(self, _refresh):
        self.assertEqual(self.get()['Cache-Control'], 'no-store')

    def test_bad_parameters_are_400(self, _refresh):
        for params in ({'radius': 10}, {'radius': 9000}, {'threshold': -1}, {'zone': 500}, {'ids': 'a,b'}, {'radius': 'x'}):
            with self.subTest(params=params):
                self.assertEqual(self.get(**params).status_code, 400)
        self.assertEqual(self.client.get(self.URL).status_code, 400)   # no lat/lng


class LiveStationStatusTests(SpatialFixture):
    """refresh_station_status reads the public GBFS feed and updates available_bikes, at most once a minute."""

    def setUp(self):
        from api import spatial
        spatial._station_status_fetched[0] = 0.0

    def test_updates_bikes_from_feed(self):
        from api.spatial import refresh_station_status
        feed = {'data': {'stations': [{'station_id': '1', 'num_bikes_available': 9}, {'station_id': '77', 'num_bikes_available': 4}]}}
        with mock.patch('api.spatial.requests.get') as get:
            get.return_value.json.return_value = feed
            get.return_value.raise_for_status.return_value = None
            self.assertTrue(refresh_station_status())
            self.assertFalse(refresh_station_status())           # second call inside a minute does nothing
            self.assertEqual(get.call_count, 1)
        self.near.refresh_from_db()
        self.assertEqual(self.near.available_bikes, 9)

    def test_feed_failure_keeps_old_numbers(self):
        from api.spatial import refresh_station_status
        with mock.patch('api.spatial.requests.get', side_effect=requests.ConnectionError):
            self.assertFalse(refresh_station_status())
        self.near.refresh_from_db()
        self.assertEqual(self.near.available_bikes, 2)


class BusStopsNearbyTests(SpatialFixture):
    def test_nearby_stops_with_distance_and_routes(self):
        lng, lat = CENTRE
        data = self.client.get('/api/bus-stops/nearby/', {'lat': lat, 'lng': lng, 'distance': 0.5}).json()
        names = [f['properties']['name'] for f in data['features']]
        self.assertEqual(names, ['Stop A', 'Stop B'])            # nearest first, Stop Far excluded
        first = data['features'][0]['properties']
        self.assertAlmostEqual(first['distance_m'], 33, delta=3)
        self.assertEqual(first['routes'], ['15'])                # 46A is 500 m away, not within 20 m

    def test_default_limit_is_five_and_limit_param(self):
        lng, lat = CENTRE
        for i in range(8):
            BusStop.objects.create(stop_id=f'X{i}', name=f'Extra {i}', location=Point(lng - 0.0001 * (i + 1), lat, srid=4326))
        self.assertEqual(len(self.client.get('/api/bus-stops/nearby/', {'lat': lat, 'lng': lng}).json()['features']), 5)
        self.assertEqual(len(self.client.get('/api/bus-stops/nearby/', {'lat': lat, 'lng': lng, 'limit': 2}).json()['features']), 2)

    def test_near_park(self):
        data = self.client.get('/api/bus-stops/near_park/', {'park_id': self.park.id, 'distance': 150}).json()
        self.assertEqual([f['properties']['name'] for f in data['features']], ['Stop A'])
        self.assertEqual(self.client.get('/api/bus-stops/near_park/').status_code, 400)

    def test_bad_input_is_400(self):
        lng, lat = CENTRE
        for params in ({}, {'lat': 'x', 'lng': lng}, {'lat': lat, 'lng': lng, 'distance': 50}, {'lat': lat, 'lng': lng, 'limit': 0}):
            with self.subTest(params=params):
                self.assertEqual(self.client.get('/api/bus-stops/nearby/', params).status_code, 400)


class WalkingRouteTests(SpatialFixture):
    URL = '/api/route/'

    def osrm_reply(self, distance=420.0):
        reply = mock.Mock()
        reply.raise_for_status.return_value = None
        reply.json.return_value = {'code': 'Ok', 'routes': [{
            'distance': distance, 'duration': 300,
            'geometry': {'type': 'LineString', 'coordinates': [[-6.26, 53.347], [-6.26, 53.349], [-6.26, 53.35]]},
        }]}
        return reply

    def test_osrm_route_to_station(self):
        lng, lat = CENTRE
        with mock.patch('api.spatial.requests.get', return_value=self.osrm_reply()) as get:
            data = self.client.get(self.URL, {'lat': lat, 'lng': lng, 'station': self.mid.id}).json()
        self.assertEqual(data['source'], 'osrm')
        self.assertEqual(data['distance_m'], 420)
        self.assertEqual(data['duration_min'], 5)                # 420 m at 5 km/h
        self.assertEqual(data['station']['name'], 'Mid Dock')
        self.assertAlmostEqual(data['straight_line_m'], 333, delta=5)
        self.assertIn('/foot/', get.call_args[0][0])

    def test_falls_back_to_straight_line(self):
        lng, lat = CENTRE
        with mock.patch('api.spatial.requests.get', side_effect=requests.Timeout):
            data = self.client.get(self.URL, {'lat': lat, 'lng': lng, 'station': self.mid.id}).json()
        self.assertEqual(data['source'], 'straight_line')
        self.assertAlmostEqual(data['distance_m'], 333, delta=5)  # ST_Distance on the spheroid
        self.assertEqual(data['duration_min'], 4)
        self.assertEqual(len(data['geometry']['coordinates']), 2)

    def test_bad_osrm_answer_falls_back(self):
        lng, lat = CENTRE
        reply = mock.Mock()
        reply.raise_for_status.return_value = None
        reply.json.return_value = {'code': 'NoRoute', 'routes': []}
        with mock.patch('api.spatial.requests.get', return_value=reply):
            data = self.client.get(self.URL, {'lat': lat, 'lng': lng, 'to_lat': lat + 0.003, 'to_lng': lng}).json()
        self.assertEqual(data['source'], 'straight_line')
        self.assertNotIn('station', data)

    def test_errors(self):
        lng, lat = CENTRE
        self.assertEqual(self.client.get(self.URL, {'lat': lat, 'lng': lng}).status_code, 400)                    # no end
        self.assertEqual(self.client.get(self.URL, {'lat': lat, 'lng': lng, 'station': 'abc'}).status_code, 400)
        self.assertEqual(self.client.get(self.URL, {'lat': lat, 'lng': lng, 'station': 99999}).status_code, 404)
        self.assertEqual(self.client.get(self.URL, {'station': self.mid.id}).status_code, 400)                    # no start
        with mock.patch('api.spatial.requests.get', side_effect=requests.Timeout):
            far = self.client.get(self.URL, {'lat': 51.9, 'lng': -8.47, 'station': self.mid.id})               # Cork
        self.assertEqual(far.status_code, 400)


class WithinMetresIndexTests(SpatialFixture):
    def test_bbox_prefilter_is_in_the_sql(self):
        """within_metres adds && (bboverlaps) on the raw column so the GIST index is used before ST_DWithin."""
        from api.views import within_metres
        lng, lat = CENTRE
        sql = str(within_metres(Station.objects.all(), 'location', Point(lng, lat, srid=4326), 500).query)
        self.assertIn('&&', sql)
        self.assertIn('ST_DWithin', sql)
