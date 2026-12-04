# Based on Week 6 lab (api/urls.py)
from django.urls import path, include
from rest_framework.routers import DefaultRouter

from .views import (
    BusRouteViewSet,
    BusStopViewSet,
    BusVehicleViewSet,
    CycleLaneViewSet,
    FavouriteStationViewSet,
    MyFavouriteViewSet,
    me,
    ParkViewSet,
    StationViewSet,
)

router = DefaultRouter()
router.register(r'stations', StationViewSet)
router.register(r'lanes', CycleLaneViewSet)
router.register(r'parks', ParkViewSet)
router.register(r'bus-routes', BusRouteViewSet)
router.register(r'bus-stops', BusStopViewSet)
router.register(r'bus-vehicles', BusVehicleViewSet)
router.register(r'favourites', FavouriteStationViewSet)
router.register(r'my-favourites', MyFavouriteViewSet, basename='my-favourite')  # Part 3. Needs a login.

urlpatterns = [
    path('me/', me, name='api_me'),
    path('', include(router.urls)),
]
