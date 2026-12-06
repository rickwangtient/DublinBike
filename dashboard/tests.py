# Part 3 tests: register, login, logout, demo user command, secure cookie settings and service worker rules.
# Run: docker compose exec web python manage.py test
import importlib.util
import io
import os
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

User = get_user_model()
GOOD_PASSWORD = 'a-Long-test-passphrase-91'   # test only, not a real account


class AuthPagesTests(TestCase):
    def test_map_page_is_public(self):
        response = self.client.get(reverse('dashboard_index'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="panel"')

    def test_login_and_register_pages_render_labelled_fields_with_csrf(self):
        for name in ('login', 'register'):
            response = self.client.get(reverse(name))
            self.assertEqual(response.status_code, 200)
            self.assertContains(response, 'csrfmiddlewaretoken')
            self.assertContains(response, '<label class="form-label" for="id_username">')
            self.assertContains(response, 'type="submit"')

    def test_register_creates_user_and_logs_in(self):
        response = self.client.post(reverse('register'), {
            'username': 'newrider', 'password1': GOOD_PASSWORD, 'password2': GOOD_PASSWORD,
        })
        self.assertRedirects(response, reverse('dashboard_index'))
        self.assertTrue(User.objects.filter(username='newrider').exists())
        self.assertEqual(self.client.get('/api/me/').json(), {'authenticated': True, 'username': 'newrider'})

    def test_register_shows_clear_errors(self):
        response = self.client.post(reverse('register'), {
            'username': 'newrider', 'password1': GOOD_PASSWORD, 'password2': 'different',
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'invalid-feedback')
        self.assertContains(response, 'aria-invalid="true"')
        self.assertFalse(User.objects.filter(username='newrider').exists())

    def test_register_rejects_weak_and_duplicate(self):
        User.objects.create_user('taken', password=GOOD_PASSWORD)
        weak = self.client.post(reverse('register'), {'username': 'x1', 'password1': '12345678', 'password2': '12345678'})
        self.assertContains(weak, 'invalid-feedback')
        dup = self.client.post(reverse('register'), {'username': 'taken', 'password1': GOOD_PASSWORD, 'password2': GOOD_PASSWORD})
        self.assertContains(dup, 'already exists')

    def test_register_ignores_offsite_next(self):
        response = self.client.post(reverse('register'), {
            'username': 'newrider', 'password1': GOOD_PASSWORD, 'password2': GOOD_PASSWORD,
            'next': 'https://evil.example/steal',
        })
        self.assertRedirects(response, reverse('dashboard_index'))

    def test_login_good_and_bad(self):
        User.objects.create_user('rider', password=GOOD_PASSWORD)
        bad = self.client.post(reverse('login'), {'username': 'rider', 'password': 'wrong'})
        self.assertEqual(bad.status_code, 200)
        self.assertContains(bad, 'role="alert"')
        self.assertFalse(self.client.get('/api/me/').json()['authenticated'])
        good = self.client.post(reverse('login'), {'username': 'rider', 'password': GOOD_PASSWORD})
        self.assertRedirects(good, '/', fetch_redirect_response=False)
        self.assertTrue(self.client.get('/api/me/').json()['authenticated'])

    def test_logout_needs_post_and_logs_out(self):
        User.objects.create_user('rider', password=GOOD_PASSWORD)
        self.client.login(username='rider', password=GOOD_PASSWORD)
        self.assertEqual(self.client.get(reverse('logout')).status_code, 405)
        self.assertTrue(self.client.get('/api/me/').json()['authenticated'])
        response = self.client.post(reverse('logout'))
        self.assertRedirects(response, '/', fetch_redirect_response=False)
        self.assertFalse(self.client.get('/api/me/').json()['authenticated'])

    def test_login_post_without_csrf_token_is_rejected(self):
        from django.test import Client
        strict = Client(enforce_csrf_checks=True)
        User.objects.create_user('rider', password=GOOD_PASSWORD)
        response = strict.post(reverse('login'), {'username': 'rider', 'password': GOOD_PASSWORD})
        self.assertEqual(response.status_code, 403)

    def test_me_is_never_cached(self):
        response = self.client.get('/api/me/')
        self.assertEqual(response.status_code, 200)
        self.assertIn('no-store', response['Cache-Control'])


class DemoUserCommandTests(TestCase):
    def run_command(self, **env):
        out = io.StringIO()
        with mock.patch.dict(os.environ, env, clear=False):
            call_command('create_demo_user', stdout=out)
        return out.getvalue()

    def test_creates_and_updates_user_from_env(self):
        text = self.run_command(DEMO_USER='demo', DEMO_PASSWORD=GOOD_PASSWORD)
        self.assertIn("'demo' created", text)
        self.assertNotIn(GOOD_PASSWORD, text)
        self.assertTrue(self.client.login(username='demo', password=GOOD_PASSWORD))
        self.assertIn('updated', self.run_command(DEMO_USER='demo', DEMO_PASSWORD='another-Passphrase-77'))
        self.assertTrue(self.client.login(username='demo', password='another-Passphrase-77'))

    def test_skips_when_env_missing(self):
        env = {k: v for k, v in os.environ.items() if k not in ('DEMO_USER', 'DEMO_PASSWORD')}
        out = io.StringIO()
        with mock.patch.dict(os.environ, env, clear=True):
            call_command('create_demo_user', stdout=out)
        self.assertIn('no demo user created', out.getvalue())
        self.assertEqual(User.objects.count(), 0)


class CookieSettingsTests(TestCase):
    """SESSION_COOKIE_SECURE and CSRF_COOKIE_SECURE both follow the SECURE_COOKIES flag."""

    def load_settings(self, flag):
        env = dict(os.environ)
        env.pop('SECURE_COOKIES', None)
        if flag is not None:
            env['SECURE_COOKIES'] = flag
        spec = importlib.util.spec_from_file_location('settings_probe', Path(settings.BASE_DIR) / 'dublin_bike' / 'settings.py')
        module = importlib.util.module_from_spec(spec)
        with mock.patch.dict(os.environ, env, clear=True):
            spec.loader.exec_module(module)
        return module

    def test_secure_when_flag_true(self):
        module = self.load_settings('True')
        self.assertTrue(module.SESSION_COOKIE_SECURE)
        self.assertTrue(module.CSRF_COOKIE_SECURE)

    def test_not_secure_by_default_for_local_http(self):
        module = self.load_settings(None)
        self.assertFalse(module.SESSION_COOKIE_SECURE)
        self.assertFalse(module.CSRF_COOKIE_SECURE)

    def test_production_compose_sets_the_flag(self):
        compose = (Path(settings.BASE_DIR) / 'compose.prod.yaml').read_text()
        self.assertIn('SECURE_COOKIES: "True"', compose)


class ServiceWorkerTests(TestCase):
    def test_version_and_private_paths(self):
        text = self.client.get('/sw.js').content.decode()
        self.assertIn('dublin-bike-v7', text)
        for prefix in ('/accounts/', '/api/me/', '/api/my-favourites/'):
            self.assertIn(prefix, text)


class MapPanelTabsTests(TestCase):
    """The side panel / bottom sheet is split into three tabs plus a results view."""

    def test_tablist_tabs_and_panels(self):
        html = self.client.get(reverse('dashboard_index')).content.decode()
        self.assertEqual(html.count('role="tablist"'), 1)
        self.assertEqual(html.count('role="tab"'), 3)
        self.assertEqual(html.count('role="tabpanel"'), 3)
        for name in ('bikes', 'transport', 'places'):
            self.assertIn(f'id="tab-{name}"', html)
            self.assertIn(f'aria-controls="tabpanel-{name}"', html)
            self.assertIn(f'aria-labelledby="tab-{name}"', html)
        # Only the first tab starts selected, and the results view starts hidden.
        tablist = html.split('role="tablist"')[1].split('id="tabpanel-bikes"')[0]
        self.assertEqual(tablist.count('aria-selected="true"'), 1)
        self.assertEqual(tablist.count('aria-selected="false"'), 2)
        self.assertIn('id="results-view"', html)

    def test_controls_sit_on_the_right_tab(self):
        html = self.client.get(reverse('dashboard_index')).content.decode()
        bikes = html.split('id="tabpanel-bikes"')[1].split('id="tabpanel-transport"')[0]
        transport = html.split('id="tabpanel-transport"')[1].split('id="tabpanel-places"')[0]
        places = html.split('id="tabpanel-places"')[1]
        for needle in ('id="nearest-me"', 'id="min-bikes"', 'id="show-stations"', 'id="my-favourites-card"', 'id="favourite-form"'):
            self.assertIn(needle, bikes)
        for needle in ('id="route-filter-search"', 'id="show-bus-routes"', 'id="show-bus-stops"', 'id="show-live-buses"', 'id="show-lanes"'):
            self.assertIn(needle, transport)
        for needle in ('id="show-parks"', 'id="park-select"', 'id="park-search"'):
            self.assertIn(needle, places)


class Part4MapPageTests(TestCase):
    """Part 4. Leaflet and plugins are self-hosted, and the new controls are on the page."""

    def test_no_cdn_and_vendor_scripts(self):
        html = self.client.get('/').content.decode()
        self.assertNotIn('unpkg.com/leaflet', html)
        self.assertNotIn('cdn.jsdelivr.net', html)
        for path in ('/static/vendor/leaflet/leaflet.js', '/static/vendor/leaflet/leaflet.css',
                     '/static/vendor/geoman/leaflet-geoman.min.js', '/static/vendor/markercluster/leaflet.markercluster.js',
                     '/static/vendor/bootstrap/bootstrap.min.css', '/static/js/map-tools.js'):
            self.assertIn(path, html)

    def test_part4_controls_present(self):
        html = self.client.get('/').content.decode()
        for element_id in ('draw-polygon', 'draw-circle', 'draw-line', 'area-buffer', 'alert-toggle',
                           'alert-radius', 'alert-threshold', 'stop-results', 'stops-heading', 'route-summary', 'toasts'):
            self.assertIn(f'id="{element_id}"', html)

    def test_service_worker_precaches_vendor_files(self):
        text = self.client.get('/sw.js').content.decode()
        self.assertIn('dublin-bike-v7', text)
        self.assertIn('/static/vendor/geoman/leaflet-geoman.min.js', text)
        self.assertNotIn('unpkg.com', text)


class Part5PageTests(TestCase):
    """Heatmap switch, busiest-times chart, live-updated note, new theme colour and offline cache."""

    def test_page_has_availability_controls_and_chart(self):
        response = self.client.get(reverse('dashboard_index'))
        for needle in ('id="show-heatmap"', 'role="switch"', 'id="city-busiest"', 'id="live-updated"',
                       'id="chart-box"', 'id="chart-table"', '/static/js/insights.js', '#0b4f4a'):
            self.assertContains(response, needle)

    def test_service_worker_caches_insights(self):
        text = self.client.get('/sw.js').content.decode()
        self.assertIn('/static/js/insights.js', text)

    def test_manifest_theme_colour(self):
        data = self.client.get('/manifest.webmanifest').json()
        self.assertEqual(data['theme_color'], '#0b4f4a')

    def test_palette_variables_light_and_dark(self):
        css = (Path(settings.BASE_DIR) / 'static' / 'css' / 'ui.css').read_text()
        self.assertIn('--db-primary: #0f766e', css)
        self.assertIn('--db-accent: #c2410c', css)
        self.assertIn('[data-bs-theme="dark"]', css)

    def test_recorder_service_in_production_compose(self):
        compose = (Path(settings.BASE_DIR) / 'compose.prod.yaml').read_text()
        self.assertIn('record_bikes --loop --interval 300', compose)
        self.assertIn('TRUST_PROXY_HEADERS: "True"', compose)


class ProductionSettingsTests(TestCase):
    """DEBUG is off by default, there is no fallback secret key, and CORS is not open in production."""

    def load(self, **overrides):
        env = {k: v for k, v in os.environ.items() if k not in ('DEBUG', 'CORS_ALLOWED_ORIGINS', 'SECRET_KEY')}
        env['SECRET_KEY'] = 'test-only-key'
        env.update(overrides)
        env = {k: v for k, v in env.items() if v is not None}
        spec = importlib.util.spec_from_file_location('settings_probe2', Path(settings.BASE_DIR) / 'dublin_bike' / 'settings.py')
        module = importlib.util.module_from_spec(spec)
        with mock.patch.dict(os.environ, env, clear=True):
            spec.loader.exec_module(module)
        return module

    def test_debug_defaults_off_and_cors_closed(self):
        module = self.load()
        self.assertFalse(module.DEBUG)
        self.assertFalse(module.CORS_ALLOW_ALL_ORIGINS)
        self.assertFalse(module.CORS_ALLOW_CREDENTIALS)
        self.assertEqual(module.CORS_ALLOWED_ORIGINS, [])

    def test_cors_allow_list_from_env(self):
        module = self.load(CORS_ALLOWED_ORIGINS='https://a.example, https://b.example')
        self.assertEqual(module.CORS_ALLOWED_ORIGINS, ['https://a.example', 'https://b.example'])

    def test_development_keeps_open_cors(self):
        module = self.load(DEBUG='True')
        self.assertTrue(module.DEBUG)
        self.assertTrue(module.CORS_ALLOW_ALL_ORIGINS)

    def test_missing_secret_key_refuses_to_start(self):
        from django.core.exceptions import ImproperlyConfigured
        with self.assertRaises(ImproperlyConfigured):
            self.load(SECRET_KEY=None)
