# Part 5 tests: live GBFS feed parsing, apply_station_status and the record_bikes command.
# The feed is mocked, so the tests never touch the network.
import io
from datetime import timedelta
from unittest import mock

import requests
from django.contrib.gis.geos import Point
from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from bikes.live import LiveFeedError, apply_station_status, fetch_station_status
from bikes.models import Station, StationSnapshot

FEED = {'data': {'stations': [
    {'station_id': '1', 'num_bikes_available': 7, 'num_docks_available': 13},
    {'station_id': '2', 'num_bikes_available': 0, 'num_docks_available': 30},
    {'station_id': '99', 'num_bikes_available': 4, 'num_docks_available': 1},          # not in our table
    {'station_id': '3', 'num_bikes_available': 5, 'num_docks_available': 5, 'is_installed': False},
]}}


def feed_response(payload=FEED):
    response = mock.Mock()
    response.json.return_value = payload
    response.raise_for_status.return_value = None
    return response


class LiveFeedTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        for sid, stands in ((1, 20), (2, 30), (3, 10)):
            Station.objects.create(station_id=sid, name=f'S{sid}', bike_stands=stands, available_bikes=1,
                                   location=Point(-6.26, 53.34 + sid * 0.001, srid=4326))

    def test_fetch_parses_feed_and_skips_uninstalled(self):
        with mock.patch('bikes.live.requests.get', return_value=feed_response()):
            live = fetch_station_status()
        self.assertEqual(live, {1: (7, 13), 2: (0, 30), 99: (4, 1)})

    def test_fetch_errors_become_live_feed_error(self):
        with mock.patch('bikes.live.requests.get', side_effect=requests.ConnectionError):
            with self.assertRaises(LiveFeedError):
                fetch_station_status()
        with mock.patch('bikes.live.requests.get', return_value=feed_response({'nope': 1})):
            with self.assertRaises(LiveFeedError):
                fetch_station_status()
        with mock.patch('bikes.live.requests.get', return_value=feed_response({'data': {'stations': []}})):
            with self.assertRaises(LiveFeedError):
                fetch_station_status()

    def test_apply_updates_stations_and_snapshots_once_per_run(self):
        now = timezone.now()
        self.assertEqual(apply_station_status({1: (7, 13), 2: (0, 30)}, snapshot=True, now=now), (2, 2))
        s1 = Station.objects.get(station_id=1)
        self.assertEqual((s1.available_bikes, s1.available_stands, s1.live_updated_at), (7, 13, now))
        # Same run time again: the unique constraint + ignore_conflicts means no duplicate rows.
        apply_station_status({1: (7, 13), 2: (0, 30)}, snapshot=True, now=now)
        self.assertEqual(StationSnapshot.objects.count(), 2)
        # No snapshot mode only updates the map numbers.
        apply_station_status({1: (3, 17)}, snapshot=False)
        self.assertEqual(StationSnapshot.objects.count(), 2)
        self.assertEqual(Station.objects.get(station_id=1).available_bikes, 3)


class RecordBikesCommandTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.station = Station.objects.create(station_id=1, name='S1', bike_stands=20, available_bikes=1,
                                             location=Point(-6.26, 53.34, srid=4326))

    def run_command(self, *args):
        out, err = io.StringIO(), io.StringIO()
        call_command('record_bikes', *args, stdout=out, stderr=err)
        return out.getvalue(), err.getvalue()

    def test_single_run_records_and_prunes_old_snapshots(self):
        old = StationSnapshot.objects.create(station=self.station, taken_at=timezone.now() - timedelta(days=100), bikes=1, stands=1)
        with mock.patch('bikes.live.requests.get', return_value=feed_response()):
            out, _ = self.run_command()
        self.assertIn('updated 1 stations, 1 snapshots, pruned 1', out)
        self.assertFalse(StationSnapshot.objects.filter(pk=old.pk).exists())
        self.station.refresh_from_db()
        self.assertEqual(self.station.available_bikes, 7)

    def test_no_snapshot_option(self):
        with mock.patch('bikes.live.requests.get', return_value=feed_response()):
            out, _ = self.run_command('--no-snapshot')
        self.assertIn('0 snapshots', out)
        self.assertEqual(StationSnapshot.objects.count(), 0)

    def test_feed_down_does_not_fail_deploy(self):
        with mock.patch('bikes.live.requests.get', side_effect=requests.Timeout):
            _, err = self.run_command()
        self.assertIn('Live feed unavailable', err)
        self.station.refresh_from_db()
        self.assertEqual(self.station.available_bikes, 1)

    def test_loop_survives_a_failed_run(self):
        calls = {'n': 0}

        def fake_sleep(_seconds):
            calls['n'] += 1
            if calls['n'] >= 2:
                raise KeyboardInterrupt

        responses = [requests.ConnectionError(), feed_response()]
        with mock.patch('bikes.live.requests.get', side_effect=responses), \
                mock.patch('bikes.management.commands.record_bikes.time.sleep', side_effect=fake_sleep), \
                mock.patch('bikes.management.commands.record_bikes.close_old_connections'):   # keep the test transaction
            with self.assertRaises(KeyboardInterrupt):
                self.run_command('--loop', '--interval', '10')
        self.assertEqual(StationSnapshot.objects.count(), 1)   # second run worked after the first failed
