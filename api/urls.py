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
    area_search,
    me,
    walking_route,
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
    path('area-search/', area_search, name='api_area_search'),  # Part 4
    path('route/', walking_route, name='api_walking_route'),  # Part 4
    path('', include(router.urls)),
]
