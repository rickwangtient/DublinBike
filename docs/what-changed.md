# What changed for Part 2

Talk from this list on 8 December. The laptop site is still http://localhost:8000. The public site is the Azure VM address, `https://<vm-ip>.sslip.io`.

- Bus routes and stops are loaded once from the NTA timetable and stored in PostGIS. The map draws one line per route and clusters the stops.
- The route box filters those lines. An empty box shows every route.
- Live buses come from the NTA vehicle feed. Django calls it at most once a minute, keeps Dublin Bus numbers inside greater Dublin, and the map reads `/api/bus-vehicles/`.
- A map click counts stations, routes, and live buses near that point.
- On a phone the map is on top. `/manifest.webmanifest` and `/sw.js` let the browser install the site and open the last saved data offline.
- `compose.azure.yaml` and `Caddyfile` publish only ports 80 and 443. Postgres and pgAdmin stay on the private Docker network. After the demo, deallocate the VM.


# Since the cloud deploy (nearest stations, spatial lookups)

- Every geometry column already had a GIST index from Django (`spatial_index=True`). The names are in the README.
- Nearby, near, and near-park lookups now use PostGIS `ST_DWithin` on a UTM 29N (EPSG:32629) transform, so the distance is in metres. Results are still ordered by spheroid `Distance`.
- **Nearest stations to me** asks the browser for your location, marks it on the map with an accuracy circle, and lists the five closest stations (distance, free bikes, free stands). Tap a row to fly to that station. If you are more than about 15 km from the stations, the page says so and offers the map centre instead. The location is sent only to `/api/stations/nearby/` and is not stored.
- `/api/stations/nearby/` accepts `limit` and still accepts `min_bikes`.


# Decluttered panel (tabs and a cleaner nearest view)

- The panel (side panel on desktop, bottom sheet on phones) now has three tabs: **Bikes** (nearest stations, filters, favourites, notes), **Transport** (bus route box, bus and cycle layer switches) and **Places** (parks, park search, map key). One tab shows at a time, and the last tab is remembered for the session. Arrow keys, Home and End move between tabs.
- A search result (nearest stations, a map tap, or a park) replaces the tabs with a short list of compact rows and a **Back** button. While it shows, bus stops, bus routes, live buses, cycle lanes and the other stations are hidden so the "you are here" marker is clear. **Back** restores them (only the ones that were on).
- Errors such as location denied, or being more than 15 km away, now show under the **Nearest stations to me** button instead of filling the panel.
- The service worker cache is `dublin-bike-v6` (see Part 4 below).

# Part 4: spatial tools (draw an area, bike alerts, walking route, bus stops in searches)

Innovation: advanced spatial analytics done in PostGIS through the GeoDjango ORM.

- **Draw an area**: `POST /api/area-search/`. Polygon, circle or corridor from the Places tab (Leaflet-Geoman). `ST_Buffer` in UTM 29N metres via a custom ORM `Buffer` function, `ST_Within` for stations and stops, `ST_Intersects` for parks and routes. Counts of stations, bikes, free stands, bus stops, routes and parks, with the shape outlined on the map. Input is validated (400 with a message).
- **Bike alerts (geofence)**: `GET /api/stations/geofence/`. `ST_DWithin` for the watch radius, live bikes from the Dublin Bikes GBFS feed, `watchPosition` in the browser, in-app toasts and optional system notifications. Opt in and stoppable. Nothing is stored.
- **Walking route and time**: `GET /api/route/`. OSRM foot profile (no key), with a straight-line, 5 km/h fallback using PostGIS distance.
- **Bus stops in location search**: map tap, nearest to me and park search list 5 stations and 5 bus stops (`/api/bus-stops/nearby/`, `near_park/`) with distance and the routes that pass each stop.
- **Faster searches**: `&&` bounding-box prefilter before `ST_DWithin`, so the GIST indexes are used.
- **Self-hosted libraries**: Leaflet, marker-cluster, Leaflet-Geoman and Bootstrap are in `static/vendor/` and precached. Service worker cache is `dublin-bike-v6`. No unpkg or jsDelivr requests.
- **Fixes found while testing**: while drawing, bus-stop clusters and markers swallowed taps (a corner was lost), so map markers ignore taps in drawing mode. Geoman's drawing handles got accessible names. Contrast fixed on the Back and Clear route buttons in dark mode.
- **Tests**: 22 new tests in `api/tests_spatial.py`, 3 in `dashboard/tests.py`, new checks in `tests/test_api_endpoints.py` (which can also run against the public site with `BASE=https://...`). axe is clean on phone and desktop, light and dark.
