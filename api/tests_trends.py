# Part 5 tests: PostGIS hexagon heatmap and busiest-times endpoints.
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from django.contrib.gis.geos import Point
from django.test import TestCase

from bikes.models import Station, StationSnapshot

DUBLIN = ZoneInfo('Europe/Dublin')


class HeatmapTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        # Two stations 20 m apart (same hexagon) and one 3 km away (its own hexagon).
        Station.objects.create(station_id=1, name='A', bike_stands=20, available_bikes=5, available_stands=15,
                               location=Point(-6.2600, 53.3470, srid=4326))
        Station.objects.create(station_id=2, name='B', bike_stands=10, available_bikes=10, available_stands=None,
                               location=Point(-6.2600, 53.3472, srid=4326))
        Station.objects.create(station_id=3, name='C', bike_stands=30, available_bikes=0, available_stands=30,
                               location=Point(-6.2600, 53.3740, srid=4326))

    def test_hexagons_sum_stations(self):
        response = self.client.get('/api/stations/heatmap/', {'cell': 300})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Cache-Control'], 'no-cache')
        data = response.json()
        self.assertEqual(data['type'], 'FeatureCollection')
        self.assertEqual(data['cell_m'], 300)
        feats = sorted(data['features'], key=lambda f: -f['properties']['stations'])
        self.assertEqual(len(feats), 2)
        self.assertEqual(feats[0]['geometry']['type'], 'Polygon')
        self.assertEqual(len(feats[0]['geometry']['coordinates'][0]), 7)    # hexagon: 6 corners + closing point
        top = feats[0]['properties']
        # B has no live stands figure, so stands - bikes = 0 free.
        self.assertEqual((top['stations'], top['bikes'], top['free_stands'], top['stands']), (2, 15, 15, 30))
        self.assertEqual(top['share'], 0.5)
        self.assertEqual(feats[1]['properties']['share'], 0.0)
        self.assertEqual(sum(f['properties']['stations'] for f in feats), 3)

    def test_default_and_bad_cell(self):
        self.assertEqual(self.client.get('/api/stations/heatmap/').json()['cell_m'], 300)
        for cell in ('100', '5000', 'abc'):
            with self.subTest(cell=cell):
                self.assertEqual(self.client.get('/api/stations/heatmap/', {'cell': cell}).status_code, 400)


class BusiestTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.a = Station.objects.create(station_id=1, name='A', bike_stands=20, available_bikes=5,
                                       location=Point(-6.26, 53.347, srid=4326))
        cls.b = Station.objects.create(station_id=2, name='B', bike_stands=20, available_bikes=5,
                                       location=Point(-6.26, 53.349, srid=4326))
        # Summer day (IST, UTC+1): 08:00 and 08:30 Dublin = 07:00/07:30 UTC; 17:00 Dublin; 12:00 Dublin.
        runs = [
            (datetime(2026, 7, 1, 8, 0, tzinfo=DUBLIN), {cls.a: 2, cls.b: 4}),
            (datetime(2026, 7, 1, 8, 30, tzinfo=DUBLIN), {cls.a: 4, cls.b: 6}),
            (datetime(2026, 7, 1, 12, 0, tzinfo=DUBLIN), {cls.a: 10, cls.b: 10}),
            (datetime(2026, 7, 1, 17, 0, tzinfo=DUBLIN), {cls.a: 1, cls.b: 1}),
        ]
        for when, counts in runs:
            for station, bikes in counts.items():
                StationSnapshot.objects.create(station=station, taken_at=when, bikes=bikes, stands=20 - bikes)

    def test_station_hours_in_dublin_time(self):
        data = self.client.get(f'/api/stations/{self.a.pk}/busiest/').json()
        self.assertEqual(data['scope'], 'station')
        self.assertEqual(data['timezone'], 'Europe/Dublin')
        self.assertEqual(len(data['hours']), 24)
        self.assertEqual(data['hours'][8], {'hour': 8, 'avg_bikes': 3.0, 'avg_stands': 17.0, 'samples': 2})
        self.assertIsNone(data['hours'][7]['avg_bikes'])
        self.assertEqual(data['hours_with_data'], 3)
        self.assertEqual(data['busiest_hour'], 17)
        self.assertEqual(data['quietest_hour'], 12)
        self.assertEqual(data['runs'], 4)
        self.assertTrue(data['collecting_since'].startswith('2026-07-01T08:00:00+01:00'))

    def test_city_sums_each_run_then_averages(self):
        data = self.client.get('/api/stations/busiest/').json()
        self.assertEqual(data['scope'], 'city')
        self.assertEqual(data['hours'][8]['avg_bikes'], 8.0)     # (2+4 + 4+6) / 2 runs
        self.assertEqual(data['hours'][8]['samples'], 2)
        self.assertEqual(data['hours'][12]['avg_bikes'], 20.0)
        self.assertEqual(data['busiest_hour'], 17)

    def test_empty_history_is_honest(self):
        StationSnapshot.objects.all().delete()
        data = self.client.get('/api/stations/busiest/').json()
        self.assertIsNone(data['collecting_since'])
        self.assertEqual((data['runs'], data['hours_with_data'], data['days']), (0, 0, 0))
        self.assertIsNone(data['busiest_hour'])

    def test_unknown_station_is_404(self):
        self.assertEqual(self.client.get('/api/stations/999999/busiest/').status_code, 404)
