# Part 5 tests: failed-login throttling (5 per username + IP in 15 minutes) and the client IP behind Caddy.
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from dashboard import throttle
from dashboard.models import FailedLogin

PASSWORD = 'a-Long-test-passphrase-91'   # test only


class ThrottleLoginTests(TestCase):
    def setUp(self):
        get_user_model().objects.create_user('alice', password=PASSWORD)
        self.url = reverse('login')

    def attempt(self, password, username='alice', **extra):
        return self.client.post(self.url, {'username': username, 'password': password}, **extra)

    def test_five_failures_lock_even_the_right_password(self):
        for i in range(4):
            self.assertEqual(self.attempt('wrong').status_code, 200)
        response = self.attempt('wrong')
        self.assertEqual(response.status_code, 429)
        self.assertContains(response, 'Too many failed login attempts', status_code=429)
        self.assertContains(response, 'about 15 minutes', status_code=429)
        response = self.attempt(PASSWORD)
        self.assertEqual(response.status_code, 429)
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_warning_when_few_attempts_left(self):
        for _ in range(2):
            self.assertNotContains(self.attempt('wrong'), 'more failed attempt')
        self.assertContains(self.attempt('wrong'), '2 more failed attempts will pause')
        self.assertContains(self.attempt('wrong'), '1 more failed attempt will pause')

    def test_username_case_does_not_bypass(self):
        for name in ('alice', 'ALICE', 'Alice', 'aLiCe', 'alicE'):
            self.attempt('wrong', username=name)
        self.assertEqual(self.attempt(PASSWORD).status_code, 429)

    def test_success_clears_count(self):
        for _ in range(4):
            self.attempt('wrong')
        response = self.attempt(PASSWORD)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(FailedLogin.objects.filter(username='alice').count(), 0)

    def test_lock_expires_after_window(self):
        for _ in range(5):
            self.attempt('wrong')
        FailedLogin.objects.update(attempted_at=timezone.now() - timedelta(minutes=16))
        self.assertEqual(self.attempt(PASSWORD).status_code, 302)

    def test_other_ip_is_not_locked(self):
        for _ in range(5):
            self.attempt('wrong')
        self.assertEqual(self.attempt(PASSWORD, REMOTE_ADDR='10.0.0.9').status_code, 302)

    def test_per_ip_limit_against_spraying(self):
        for i in range(throttle.IP_LIMIT):
            self.attempt('wrong', username=f'user{i}')
        self.assertEqual(self.attempt(PASSWORD).status_code, 429)


class ClientIpTests(TestCase):
    def setUp(self):
        self.rf = RequestFactory()

    def request(self, xff=None, remote='172.18.0.5'):
        extra = {'REMOTE_ADDR': remote}
        if xff:
            extra['HTTP_X_FORWARDED_FOR'] = xff
        return self.rf.post('/accounts/login/', **extra)

    @override_settings(TRUST_PROXY_HEADERS=False)
    def test_header_ignored_without_proxy_flag(self):
        self.assertEqual(throttle.client_ip(self.request('1.2.3.4')), '172.18.0.5')

    @override_settings(TRUST_PROXY_HEADERS=True)
    def test_rightmost_entry_used_behind_caddy(self):
        # A client can prepend a fake address; Caddy appends the real one last.
        self.assertEqual(throttle.client_ip(self.request('6.6.6.6, 203.0.113.7')), '203.0.113.7')
        self.assertEqual(throttle.client_ip(self.request()), '172.18.0.5')

    @override_settings(TRUST_PROXY_HEADERS=True)
    def test_garbage_header_is_safe(self):
        self.assertEqual(throttle.client_ip(self.request('not-an-ip')), '0.0.0.0')

    @override_settings(TRUST_PROXY_HEADERS=True)
    def test_spoofed_header_cannot_dodge_lock_behind_caddy(self):
        get_user_model().objects.create_user('bob', password=PASSWORD)
        for i in range(5):
            self.client.post(reverse('login'), {'username': 'bob', 'password': 'x'},
                             HTTP_X_FORWARDED_FOR=f'9.9.9.{i}, 203.0.113.7')
        response = self.client.post(reverse('login'), {'username': 'bob', 'password': PASSWORD},
                                    HTTP_X_FORWARDED_FOR='1.1.1.1, 203.0.113.7')
        self.assertEqual(response.status_code, 429)
