"""Part 5. Live Dublin Bikes availability from the public JCDecaux GBFS feed (no key needed).

fetch_station_status()  -> {station_id: (bikes, free_stands)} or raises LiveFeedError
apply_station_status()  -> updates Station rows, and optionally writes one StationSnapshot per station

Used by the record_bikes command (every 5 minutes on the VM, and once on deploy)
and by the bike-alert endpoint (api.spatial.refresh_station_status).
"""
import os

import requests
from django.db import transaction
from django.utils import timezone

STATION_STATUS_URL = os.environ.get(
    'STATION_STATUS_URL', 'https://api.cyclocity.fr/contracts/dublin/gbfs/v2/station_status.json'
)


class LiveFeedError(Exception):
    """The feed could not be read or was not in the expected format."""


def fetch_station_status(timeout=10):
    """Download station_status.json and return {station_id: (bikes, free_stands)}."""
    if not STATION_STATUS_URL:
        raise LiveFeedError('STATION_STATUS_URL is empty')
    try:
        response = requests.get(STATION_STATUS_URL, timeout=timeout)
        response.raise_for_status()
        rows = response.json()['data']['stations']
        live = {}
        for row in rows:
            if row.get('is_installed') is False:
                continue
            live[int(row['station_id'])] = (
                max(0, int(row['num_bikes_available'])),
                max(0, int(row.get('num_docks_available') or 0)),
            )
    except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
        raise LiveFeedError(str(exc)) from exc
    if not live:
        raise LiveFeedError('feed had no stations')
    return live


def apply_station_status(live, snapshot=False, now=None):
    """Write live numbers to Station (and StationSnapshot if snapshot=True). Returns (updated, snapshots)."""
    from bikes.models import Station, StationSnapshot

    now = now or timezone.now()
    stations = list(Station.objects.filter(station_id__in=live.keys()))
    for station in stations:
        station.available_bikes, station.available_stands = live[station.station_id]
        station.live_updated_at = now
    with transaction.atomic():
        Station.objects.bulk_update(stations, ['available_bikes', 'available_stands', 'live_updated_at'])
        rows = []
        if snapshot:
            rows = StationSnapshot.objects.bulk_create(
                [StationSnapshot(station=s, taken_at=now, bikes=s.available_bikes, stands=s.available_stands) for s in stations],
                ignore_conflicts=True,
            )
    return len(stations), len(rows)
