# Based on Week 6 lab models (cities/models.py and regions/models.py)
from django.conf import settings
from django.contrib.gis.db import models


class Station(models.Model):
    """A Dublin Bikes station (point)."""

    station_id = models.IntegerField(unique=True)
    name = models.CharField(max_length=100)
    address = models.CharField(max_length=200, blank=True)
    bike_stands = models.PositiveIntegerField()
    available_bikes = models.PositiveIntegerField(default=0)
    # Part 5. Free docks and the time of the last live update (Dublin Bikes GBFS feed). Empty until the first update.
    available_stands = models.PositiveIntegerField(null=True, blank=True)
    live_updated_at = models.DateTimeField(null=True, blank=True)
    location = models.PointField(srid=4326)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return self.name


class StationSnapshot(models.Model):
    """Part 5. Bikes and free stands at one station at one time, recorded about every 5 minutes.

    Every row of one recording run shares the same taken_at, so a city-wide total is a GROUP BY taken_at.
    Used for the busiest-times charts (average by hour of day).
    """

    station = models.ForeignKey(Station, on_delete=models.CASCADE, related_name='snapshots')
    taken_at = models.DateTimeField(db_index=True)
    bikes = models.PositiveIntegerField()
    stands = models.PositiveIntegerField()   # free docks at that time

    class Meta:
        ordering = ['-taken_at']
        indexes = [models.Index(fields=['station', 'taken_at'], name='snapshot_station_time')]
        constraints = [models.UniqueConstraint(fields=['station', 'taken_at'], name='unique_snapshot_per_run')]

    def __str__(self):
        return f'{self.station.name} {self.taken_at:%Y-%m-%d %H:%M} {self.bikes} bikes'


class CycleLane(models.Model):
    """A cycle lane or cycleway (line)."""

    name = models.CharField(max_length=100)
    lane_type = models.CharField(max_length=50, blank=True)
    path = models.LineStringField(srid=4326)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return self.name


class Park(models.Model):
    """A park or green space (polygon)."""

    name = models.CharField(max_length=100)
    area = models.MultiPolygonField(srid=4326)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return self.name


class FavouriteStation(models.Model):
    """A station a user has saved. Used for create, update and delete."""

    station = models.ForeignKey(Station, on_delete=models.CASCADE, related_name='favourites')
    nickname = models.CharField(max_length=50)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.nickname} ({self.station.name})"


class UserFavourite(models.Model):
    """Part 3. A station a logged-in user has starred. One row per user and station."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='favourite_stations')
    station = models.ForeignKey(Station, on_delete=models.CASCADE, related_name='starred_by')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['station__name']
        constraints = [
            models.UniqueConstraint(fields=['user', 'station'], name='unique_user_station_favourite'),
        ]

    def __str__(self):
        return f"{self.user} ★ {self.station.name}"


class BusRoute(models.Model):
    """Part 2. One Dublin Bus route, drawn as a line. Same idea as a cycle lane."""

    route_id = models.CharField(max_length=50, unique=True)
    short_name = models.CharField(max_length=20)
    name = models.CharField(max_length=200)
    path = models.LineStringField(srid=4326)

    class Meta:
        ordering = ['short_name', 'name']

    def __str__(self):
        return f"{self.short_name} {self.name}"


class BusStop(models.Model):
    """Part 2. One bus stop, drawn as a point. Same idea as a bike station."""

    stop_id = models.CharField(max_length=50, unique=True)
    name = models.CharField(max_length=200)
    location = models.PointField(srid=4326)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return self.name


class BusVehicle(models.Model):
    """Part 2. Latest position of one Dublin Bus, from the NTA feed."""

    vehicle_id = models.CharField(max_length=64, unique=True)
    short_name = models.CharField(max_length=20, blank=True)
    location = models.PointField(srid=4326)
    recorded_at = models.DateTimeField()
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['short_name', 'vehicle_id']

    def __str__(self):
        return f"{self.short_name} {self.vehicle_id}"
