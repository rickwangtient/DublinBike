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
