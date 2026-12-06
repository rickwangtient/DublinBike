"""Part 5. Record live Dublin Bikes availability.

    python manage.py record_bikes                 # once: update stations + one snapshot per station
    python manage.py record_bikes --loop          # forever, every 300 s (the "recorder" service in compose.prod.yaml)
    python manage.py record_bikes --no-snapshot   # only refresh the map numbers

Snapshots older than --keep-days (default 90) are deleted, so the table stays small
(115 stations x 288 runs a day is about 33,000 rows a day).
"""
import time
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.db import DatabaseError, close_old_connections
from django.utils import timezone

from bikes.live import LiveFeedError, apply_station_status, fetch_station_status


class Command(BaseCommand):
    help = 'Update station bikes/stands from the live GBFS feed and store a snapshot (optionally in a loop).'

    def add_arguments(self, parser):
        parser.add_argument('--loop', action='store_true', help='Keep running, one run every --interval seconds.')
        parser.add_argument('--interval', type=int, default=300, help='Seconds between runs in --loop mode (min 60).')
        parser.add_argument('--no-snapshot', action='store_true', help='Update stations only, no history row.')
        parser.add_argument('--keep-days', type=int, default=90, help='Delete snapshots older than this.')

    def run_once(self, options):
        from bikes.models import StationSnapshot

        live = fetch_station_status()
        updated, snaps = apply_station_status(live, snapshot=not options['no_snapshot'])
        cutoff = timezone.now() - timedelta(days=options['keep_days'])
        pruned, _ = StationSnapshot.objects.filter(taken_at__lt=cutoff).delete()
        stamp = timezone.localtime().strftime('%Y-%m-%d %H:%M:%S')
        self.stdout.write(f'{stamp} updated {updated} stations, {snaps} snapshots, pruned {pruned}')

    def handle(self, *args, **options):
        if not options['loop']:
            try:
                self.run_once(options)
            except LiveFeedError as exc:
                # On deploy a feed outage must not stop the site starting.
                self.stderr.write(f'Live feed unavailable, kept the old numbers: {exc}')
            return
        interval = max(60, options['interval'])
        self.stdout.write(f'Recording every {interval} s')
        while True:
            started = time.monotonic()
            close_old_connections()
            try:
                self.run_once(options)
            except (LiveFeedError, DatabaseError) as exc:
                # Feed down or database not migrated yet: log it and try again next time.
                self.stderr.write(f'{timezone.localtime():%Y-%m-%d %H:%M:%S} run skipped: {exc}')
            time.sleep(max(5, interval - (time.monotonic() - started)))
