# Part 3 tests: the per-user favourites API. Run: docker compose exec web python manage.py test
from django.contrib.auth import get_user_model
from django.contrib.gis.geos import Point
from django.test import Client, TestCase

from bikes.models import Station, UserFavourite

User = get_user_model()
URL = '/api/my-favourites/'
PASSWORD = 'a-Long-test-passphrase-91'   # test only


class MyFavouritesApiTests(TestCase):
    def setUp(self):
        self.station = Station.objects.create(
            station_id=1, name='Test Dock', address='1 Test St', bike_stands=20, available_bikes=5, location=Point(-6.26, 53.35))
        self.other_station = Station.objects.create(
            station_id=2, name='Other Dock', address='2 Test St', bike_stands=20, available_bikes=0, location=Point(-6.27, 53.34))
        self.alice = User.objects.create_user('alice', password=PASSWORD)
        self.bob = User.objects.create_user('bob', password=PASSWORD)

    def login(self, name='alice'):
        self.client.login(username=name, password=PASSWORD)

    def post(self, data, client=None):
        return (client or self.client).post(URL, data, content_type='application/json')

    def test_anonymous_gets_401_on_every_method(self):
        favourite = UserFavourite.objects.create(user=self.alice, station=self.station)
        self.assertEqual(self.client.get(URL).status_code, 401)
        self.assertEqual(self.post({'station': self.station.id}).status_code, 401)
        self.assertEqual(self.client.delete(f'{URL}{favourite.id}/').status_code, 401)
        self.assertEqual(UserFavourite.objects.count(), 1)

    def test_anonymous_401_has_challenge_header(self):
        self.assertIn('WWW-Authenticate', self.client.get(URL))

    def test_add_list_remove(self):
        self.login()
        created = self.post({'station': self.station.id})
        self.assertEqual(created.status_code, 201)
        body = created.json()
        self.assertEqual(body['station'], self.station.id)
        self.assertEqual(body['station_name'], 'Test Dock')
        self.assertAlmostEqual(body['latitude'], 53.35)
        listing = self.client.get(URL)
        self.assertEqual(listing.status_code, 200)
        self.assertEqual([item['station'] for item in listing.json()], [self.station.id])
        self.assertEqual(self.client.delete(f"{URL}{body['id']}/").status_code, 204)
        self.assertEqual(self.client.get(URL).json(), [])

    def test_user_comes_from_login_not_request_body(self):
        self.login()
        self.post({'station': self.station.id, 'user': self.bob.id})
        favourite = UserFavourite.objects.get()
        self.assertEqual(favourite.user, self.alice)

    def test_validation_errors_are_400(self):
        self.login()
        self.assertEqual(self.post({}).status_code, 400)
        self.assertEqual(self.post({'station': 999999}).status_code, 400)
        self.assertEqual(self.post({'station': 'abc'}).status_code, 400)
        self.assertEqual(self.post({'station': self.station.id}).status_code, 201)
        duplicate = self.post({'station': self.station.id})
        self.assertEqual(duplicate.status_code, 400)
        self.assertIn('already', str(duplicate.json()))
        self.assertEqual(UserFavourite.objects.count(), 1)

    def test_users_only_see_and_delete_their_own(self):
        mine = UserFavourite.objects.create(user=self.alice, station=self.station)
        theirs = UserFavourite.objects.create(user=self.bob, station=self.other_station)
        self.login('alice')
        self.assertEqual([item['id'] for item in self.client.get(URL).json()], [mine.id])
        self.assertEqual(self.client.delete(f'{URL}{theirs.id}/').status_code, 404)
        self.assertTrue(UserFavourite.objects.filter(id=theirs.id).exists())

    def test_two_users_can_star_the_same_station(self):
        self.login('alice')
        self.assertEqual(self.post({'station': self.station.id}).status_code, 201)
        other = Client()
        other.login(username='bob', password=PASSWORD)
        self.assertEqual(self.post({'station': self.station.id}, client=other).status_code, 201)

    def test_put_and_patch_not_allowed(self):
        favourite = UserFavourite.objects.create(user=self.alice, station=self.station)
        self.login()
        self.assertEqual(self.client.put(f'{URL}{favourite.id}/', {'station': self.other_station.id}, content_type='application/json').status_code, 405)

    def test_csrf_enforced_for_logged_in_writes(self):
        strict = Client(enforce_csrf_checks=True)
        strict.login(username='alice', password=PASSWORD)
        response = strict.post(URL, {'station': self.station.id}, content_type='application/json')
        self.assertEqual(response.status_code, 403)

    def test_station_api_stays_public(self):
        self.assertEqual(self.client.get('/api/stations/').status_code, 200)


class NearbyStationsApiTests(TestCase):
    """Stations nearby: dwithin filter, distance order, limit, min_bikes, and validation."""

    URL = '/api/stations/nearby/'

    def setUp(self):
        # 1 degree of latitude is about 111,320 m, so 0.00045 deg is about 50 m.
        self.origin = (53.35, -6.26)
        self.near = Station.objects.create(
            station_id=101, name='Near Dock', address='1 Near St',
            bike_stands=20, available_bikes=8,
            location=Point(-6.26, 53.35 + 0.00045, srid=4326),
        )
        self.mid = Station.objects.create(
            station_id=102, name='Mid Dock', address='2 Mid St',
            bike_stands=16, available_bikes=0,
            location=Point(-6.26, 53.35 + 0.0018, srid=4326),
        )
        self.far = Station.objects.create(
            station_id=103, name='Far Dock', address='3 Far St',
            bike_stands=12, available_bikes=4,
            location=Point(-6.26, 53.35 + 0.018, srid=4326),
        )
        Station.objects.create(
            station_id=199, name='Other City', address='Elsewhere',
            bike_stands=10, available_bikes=10,
            location=Point(-8.5, 51.9, srid=4326),
        )

    def nearby(self, **params):
        return self.client.get(self.URL, params)

    def names(self, response):
        return [feature['properties']['name'] for feature in response.json()['features']]

    def distances(self, response):
        return [feature['properties']['distance_m'] for feature in response.json()['features']]

    def test_missing_lat_or_lng_is_400(self):
        self.assertEqual(self.nearby(lat=53.35).status_code, 400)
        self.assertEqual(self.nearby(lng=-6.26).status_code, 400)
        empty = self.nearby()
        self.assertEqual(empty.status_code, 400)
        self.assertIn('lat', empty.json()['error'])

    def test_invalid_coordinates_are_400(self):
        for params in (
            {'lat': 'abc', 'lng': '-6.26'},
            {'lat': '53.35', 'lng': 'abc'},
            {'lat': '200', 'lng': '-6.26'},
            {'lat': '-91', 'lng': '-6.26'},
            {'lat': '53.35', 'lng': '190'},
            {'lat': '53.35', 'lng': '-181'},
        ):
            with self.subTest(params=params):
                response = self.nearby(**params)
                self.assertEqual(response.status_code, 400)
                self.assertIn('Invalid', response.json()['error'])

    def test_invalid_distance_or_limit_is_400(self):
        base = {'lat': '53.35', 'lng': '-6.26'}
        for extra in ({'distance': 'nope'}, {'distance': '-1'}, {'limit': '0'}, {'limit': '-3'}, {'limit': 'abc'}):
            with self.subTest(extra=extra):
                response = self.nearby(**base, **extra)
                self.assertEqual(response.status_code, 400)

    def test_results_are_ordered_by_distance(self):
        response = self.nearby(lat=53.35, lng=-6.26, distance=3)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.names(response), ['Near Dock', 'Mid Dock', 'Far Dock'])
        distances = self.distances(response)
        self.assertEqual(distances, sorted(distances))
        self.assertTrue(40 <= distances[0] <= 70)
        self.assertTrue(180 <= distances[1] <= 230)
        self.assertTrue(1900 <= distances[2] <= 2100)

    def test_distance_filter(self):
        # Mid Dock is about 200 m away, so 0.1 km should only return Near Dock.
        close = self.nearby(lat=53.35, lng=-6.26, distance=0.1)
        self.assertEqual(self.names(close), ['Near Dock'])
        wider = self.nearby(lat=53.35, lng=-6.26, distance=0.3)
        self.assertEqual(self.names(wider), ['Near Dock', 'Mid Dock'])

    def test_limit_returns_the_closest_n(self):
        response = self.nearby(lat=53.35, lng=-6.26, distance=3, limit=2)
        self.assertEqual(self.names(response), ['Near Dock', 'Mid Dock'])
        self.assertEqual(len(response.json()['features']), 2)

    def test_min_bikes_applies_to_nearby(self):
        # Mid Dock has no bikes free, so it drops out but order is preserved.
        response = self.nearby(lat=53.35, lng=-6.26, distance=3, min_bikes=1)
        self.assertEqual(self.names(response), ['Near Dock', 'Far Dock'])

    def test_limit_and_min_bikes_together(self):
        response = self.nearby(lat=53.35, lng=-6.26, distance=3, min_bikes=1, limit=1)
        self.assertEqual(self.names(response), ['Near Dock'])
