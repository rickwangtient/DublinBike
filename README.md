# Dublin Bike Map

A map of Dublin Bikes stations, cycle lanes, and parks. You can click the map to find stations near a point, pick a park to see stations beside it and lanes that cross it, and save a favourite station.

This is a location-based services app for the CMPU module. It uses Django, PostGIS, and Leaflet. It runs in Docker on your own computer for development, and the same stack runs on an Azure VM at https://20.250.99.120.sslip.io (see **Public site**).

## Features

- 115 Dublin Bikes stations, shown as points. Teal means 5 or more bikes are free, amber means 1 to 4, and red means none. Bike and free-stand numbers come from the live Dublin Bikes feed and the map refreshes them every minute without moving the view.
- Cycle lanes from OpenStreetMap, shown as lines.
- 60 named parks, shown as polygons.
- Click the map to find stations within a chosen distance.
- **Nearest stations to me** uses the browser location (on https or localhost) to list the five closest stations, with distance, free bikes and free stands. Your location is sent only to this app and is not stored. If you are more than about 15 km from the stations, the page says so and offers the map centre instead.
- Pick a park to find stations within 200 metres, and the lane segments that cross the park.
- Save, edit, and delete a favourite station.
- 116 Dublin Bus routes and 4339 stops. Stops group together as you zoom out. Type a route number to show only that line.
- Live Dublin Bus positions, refreshed about once a minute from the NTA feed through Django.
- **Draw an area** (Places tab): draw a polygon, a circle or a corridor (with an optional buffer) and get the stations, bikes, free stands, bus stops, bus routes and parks inside it, counted by PostGIS. See `POST /api/area-search/`.
- **Bike alerts** (Bikes tab, opt in): watch your GPS position (or the map centre) and get an in-app alert, plus an optional system notification, when you reach a station or a station nearby (or a favourite) drops below a number of bikes. Bike counts come from the live Dublin Bikes feed. Stop turns it off. See `GET /api/stations/geofence/`.
- **Walking route and time** to any station from the results list or a station popup, drawn on the map (OSRM foot profile, no key; falls back to a straight line at 5 km/h).
- **Bus stops in every location search**: map tap, nearest to me and park search list the closest 5 stations and 5 bus stops (distance and routes).
- Leaflet, Leaflet-Geoman, marker-cluster and Bootstrap are served from `static/vendor/`, not a CDN, and are precached for offline use.
- The controls are split into three tabs, **Bikes**, **Transport** and **Places**, so only one group shows at a time. Search results replace the tabs with a short list and a **Back** button, and hide the busy layers until you go back.
- **Availability heatmap** (Bikes tab, Live availability): hexagons coloured from red (few bikes) to teal (many), built by PostGIS (`ST_HexagonGrid`) from the current numbers. See `GET /api/stations/heatmap/`.
- **Busiest times**: a bar chart of average bikes by hour of day (Dublin time) for one station (popup button) or the whole city, with a table for screen readers. A `recorder` service stores a snapshot of every station every 5 minutes; the chart says when collecting started, so a short history is obvious.
- **Login throttling**: 5 failed logins for the same username and IP address in 15 minutes pause logging in for 15 minutes (HTTP 429, friendly message, a warning when 2 tries are left). A looser 20-per-IP limit stops password spraying.
- **"Liffey" colour scheme**: deep teal primary with a copper accent, in light and dark mode, through CSS variables (`static/css/ui.css`). Every colour pair passes WCAG AA (axe).
- On a phone the map is at the top. The site can be added to the home screen, and the last map data still opens if the network drops.

## Technology

- Django and Django REST Framework, with GeoJSON from `djangorestframework-gis`
- PostgreSQL and PostGIS
- Leaflet and OpenStreetMap tiles
- Bootstrap 5
- Docker Compose: Django, PostGIS, and pgAdmin

## How to run it

You need Docker Desktop. From this folder:

```bash
cp .env.example .env
```

Open `.env` and set your own `POSTGRES_PASSWORD`, `PGADMIN_DEFAULT_PASSWORD`, and `DJANGO_SECRET_KEY`. Put the NTA key in `NTA_API_KEY` for live buses. Do not commit `.env`.

```bash
docker compose up -d --build
docker compose exec web python manage.py migrate
docker compose exec web python scripts/fetch_buses.py
docker compose exec web python manage.py load_data
```

Then open:

- Map: http://localhost:8000
- API: http://localhost:8000/api/
- pgAdmin: http://localhost:5050 (email and password are in `.env`)

To refresh the bike numbers and map data:

```bash
docker compose exec web python scripts/fetch_data.py
docker compose exec web python manage.py load_data
```

`fetch_data.py` downloads stations from the Dublin Bikes feed and lanes and parks from OpenStreetMap. The OpenStreetMap servers are sometimes slow.

To run the API checks:

```bash
docker compose exec web python tests/test_api_endpoints.py
```

## How to use the map

1. Open http://localhost:8000. The map opens on Dublin city centre. On a phone the controls are in a bottom sheet: tap or drag the handle.
2. The panel has three tabs:
   - **Bikes**: **Nearest stations to me**, minimum free bikes, the tap radius, the bike station switch, **My favourites** and **Station notes**.
   - **Transport**: the bus route box, and switches for bus routes, bus stops, live buses and cycle lanes.
   - **Places**: **Draw an area**, the park switch, the park search, and the map key. **Bikes** also has the collapsible **Bike alerts**.
   The tab you used last is remembered until you close the browser tab.
3. Tap **Nearest stations to me** and allow location. The tabs are replaced by the five closest stations (distance, free bikes, free stands), and the map shows only your position and those stations. Tap a row to fly to that station. Tap **Back** to return. If you are far from Dublin, the message appears under the button and offers **Use the map centre instead**.
4. Tap an empty part of the map to see stations within the tap radius. The same results view opens, with a one-line count of bus routes and live buses nearby.
5. On **Places**, choose a park and tap **Show park** to see stations within 200 metres and the lane segments that cross it.
6. **Draw an area**: on Places choose Polygon, Circle or Corridor and tap the map (polygon: tap corners then **Finish**; circle: tap the centre, then the edge; corridor: tap along a route then **Finish**). Set a buffer in metres if you want one. The results view shows the counts, the top 5 stations and bus stops, and the shape is outlined on the map. **Back** clears it.
7. **Bike alerts**: open it on Bikes, choose GPS or the map centre, a radius and a threshold, then **Start alerts**. **Stop alerts** ends it and stops watching your location.
8. Tap the walking figure on a station row (or in its popup) for the walking route and minutes.
9. Click a station, lane, or park on the map for its details. Log in to star a station, or use **Add a note** to save a nickname and notes in **Station notes**.

## API

Station, lane, and park lists are GeoJSON. A favourite list is normal JSON.

| What | URL |
|---|---|
| All stations | `GET /api/stations/` |
| Stations with at least 5 bikes | `GET /api/stations/?min_bikes=5` |
| Stations near a point | `GET /api/stations/nearby/?lat=53.35&lng=-6.26&distance=0.5` |
| The closest 5, with a minimum of 1 bike | `GET /api/stations/nearby/?lat=53.35&lng=-6.26&distance=15&limit=5&min_bikes=1` |
| Stations inside a park | `GET /api/stations/in_park/?park_id=119` |
| Stations within 200 m of a park | `GET /api/stations/near_park/?park_id=119&distance=200` |
| Lanes that cross a park | `GET /api/lanes/through_park/?park_id=116` |
| All lanes | `GET /api/lanes/` |
| All parks | `GET /api/parks/` |
| Favourites | `GET /api/favourites/` |
| Create a favourite | `POST /api/favourites/` with `station`, `nickname`, and `notes` |
| Update a favourite | `PUT /api/favourites/<id>/` |
| Delete a favourite | `DELETE /api/favourites/<id>/` |

`distance` on `nearby` is kilometres. `distance` on `near_park` is metres. `nearby` and `near_park` add `distance_m` to each station, and results are ordered closest first. Optional `limit` on `nearby` caps how many stations are returned (at most 100). `min_bikes` also applies to `nearby` and `near_park`. Park ids change if you reload the park data, so read them from `/api/parks/`.

Creating or changing a favourite from the browser needs the page's CSRF token. The map page sends it for you.

### Accounts and "My favourites" (login is optional)

The map and every map API stay public. Register at `/accounts/register/`, log in at `/accounts/login/`, log out with the navbar button. Logged-in users can star stations in the popup and see them under **My favourites**.

| What | Request |
|---|---|
| Who am I (always 200, never cached) | `GET /api/me/` |
| My starred stations | `GET /api/my-favourites/` (401 when logged out) |
| Star a station | `POST /api/my-favourites/` with `{"station": <id>}` (400 for an unknown id or a duplicate) |
| Un-star | `DELETE /api/my-favourites/<id>/` (404 for another user's row) |

Demo user: `DEMO_USER=demo DEMO_PASSWORD=... python manage.py create_demo_user` (no password in the repo).


## Database and spatial indexing

The geometry columns are stored as PostGIS geometry with SRID 4326 (longitude and latitude). Django's GIS fields create a GIST index by default (`spatial_index=True` on `PointField`, `LineStringField` and `MultiPolygonField`), so no extra migration was needed. The development database has a GIST index on every geometry column:

| Table | Column | GIST index |
|---|---|---|
| `bikes_station` | `location` | `bikes_station_location_96936a2d_id` |
| `bikes_cyclelane` | `path` | `bikes_cyclelane_path_d52d0592_id` |
| `bikes_park` | `area` | `bikes_park_area_c8aa2165_id` |
| `bikes_busroute` | `path` | `bikes_busroute_path_80e6c597_id` |
| `bikes_busstop` | `location` | `bikes_busstop_location_3274b77d_id` |
| `bikes_busvehicle` | `location` | `bikes_busvehicle_location_1b81e915_id` |

Nearby, near-park, intersection and containment lookups can use these indexes. Distance filtering uses `ST_DWithin` after transforming the search to EPSG:32629 (UTM zone 29N, metres), because Django's `dwithin` lookup on 4326 geometry only accepts a distance in degrees.

## Architecture

The browser loads the map page and then asks the Django API for GeoJSON. Django reads PostGIS and sends the features back. Leaflet draws them on OpenStreetMap tiles. pgAdmin is only for looking at the database.

```mermaid
flowchart LR
    Browser["Browser<br/>Leaflet map"] -->|"HTTP :8000"| Django["Django web container<br/>pages and GeoJSON API"]
    Django -->|"SQL"| PostGIS["PostGIS container<br/>stations, lanes, parks"]
    Browser -->|"HTTP :5050"| PgAdmin["pgAdmin container"]
    PgAdmin --> PostGIS
```

`compose.yaml` puts the three containers on one Docker network. The web container reaches the database at the host name `db`. Passwords come from `.env` and are not written in the code.

## Database

PostGIS 16 (3.4) in Docker, locally (`compose.yaml`) and on the Azure VM (`compose.prod.yaml`, private to the Docker network). All geometry is stored in SRID 4326 (GPS longitude and latitude), with a GIST index on every geometry column (see the table above).

| Table | Geometry | Main fields |
|---|---|---|
| `bikes_station` | Point `location` | `station_id`, `name`, `address`, `bike_stands`, `available_bikes`, `available_stands`, `live_updated_at` |
| `bikes_stationsnapshot` | none | `station` (foreign key), `taken_at`, `bikes`, `stands`; index on (`station`, `taken_at`), one row per station per run |
| `bikes_cyclelane` | Line `path` | `name`, `lane_type` |
| `bikes_park` | MultiPolygon `area` | `name` |
| `bikes_busroute` / `bikes_busstop` / `bikes_busvehicle` | Line / Point / Point | route numbers, stop names, live bus positions |
| `bikes_favouritestation` | none | `station` (foreign key), `nickname`, `notes`, `created_at` |
| `bikes_userfavourite` | none | per-user starred stations (`user`, `station`) |
| `dashboard_failedlogin` | none | failed logins (`username`, `ip`, `attempted_at`) for the throttle |

How the spatial queries work:

- **Distances in metres.** Searches are transformed to EPSG:32629 (UTM zone 29N) and tested with `ST_DWithin`, because Django's `dwithin` on 4326 geometry only accepts degrees. Each one is first filtered with `&&` (bounding box) on the raw 4326 column so the GIST index is used, then `ST_DWithin` gives the exact answer (`within_metres` in `api/spatial.py`). Results are ordered by `ST_Distance` in the same projection.
- **Inside or beside a park:** `ST_Within` for stations inside the polygon, the same metre search for stations near the edge.
- **Crossing a park:** `ST_Intersects` on cycle lanes.
- **Draw an area:** `ST_Buffer` in UTM metres, then `ST_Within` / `ST_Intersects`.
- **Heatmap:** one SQL statement: `ST_Transform` to 32629, `ST_HexagonGrid` over `ST_Extent` of the stations, `ST_Intersects` to put each station in a hexagon, `GROUP BY` to sum bikes and stands, then `ST_Transform` back to 4326 and `ST_AsGeoJSON` (`api/trends.py`).
- **Busiest times:** `ExtractHour` in the Europe/Dublin time zone with `Avg` over the snapshots.

## Screenshot

![Dublin Bike map showing stations, cycle lanes, and parks](docs/map.png)

## Public site

On Azure the same Docker stack sits behind Caddy, so the map is `https://<vm-address>.sslip.io`. Postgres and pgAdmin are not opened. Ports 22, 80, and 443 are the ones that matter. After the demo, deallocate the VM so it stops using the student credit:

```bash
az vm deallocate -g dublinbike-rg -n dublinbike
```

The live VM is `dublinbike` (Standard_B2als_v2, Switzerland North, resource group `dublinbike-rg`). The VM is created in the Azure portal, then `deploy/setup_vm.sh` installs Docker on it and `compose.prod.yaml` starts the site. See `deploy/DEPLOY.md` for the steps.

### Spatial endpoints (Part 4)

| What | Request |
|---|---|
| Bus stops near a point, nearest first, with routes | `GET /api/bus-stops/nearby/?lat=53.35&lng=-6.26&distance=0.5&limit=5` (`distance` km, max 5; `limit` default 5) |
| Bus stops near a park edge | `GET /api/bus-stops/near_park/?park_id=3&distance=200&limit=5` (`distance` metres) |
| Draw an area | `POST /api/area-search/` with `{"geometry": <GeoJSON Polygon, MultiPolygon, Point or LineString>, "buffer_m": 0-2000}` |
| Bike alerts | `GET /api/stations/geofence/?lat=&lng=&radius=500&threshold=3&zone=40&ids=1,2` |
| Walking route | `GET /api/route/?lat=&lng=&station=<id>` or `&to_lat=&to_lng=` |

**Area search.** A Point plus `buffer_m` is a circle, a LineString plus `buffer_m` is a corridor, and a Polygon can be used as drawn or grown by a buffer. The buffer is `ST_Buffer` run in EPSG:32629 (metres) through a small `Buffer` function in `api/spatial.py`, then transformed back to 4326. Stations and bus stops are matched with `ST_Within`, parks and bus routes with `ST_Intersects`, and the area in m² is measured in the same UTM projection (by GEOS, in Python, before the query, for the size limit). The response has `counts` (stations, bikes, stands, free_stands, bus_stops, bus_routes, parks), `area_m2`, the searched `area` outline, `stations` and `bus_stops` as GeoJSON, `parks` and `bus_routes`. Bad input is a 400 with a message: not GeoJSON, wrong type, self-intersecting, outside Ireland (or latitude and longitude swapped), more than 1000 points, more than 25 km², or a bad buffer. It is read only, so it needs no login or CSRF token.

**Bike alerts.** The geofence endpoint returns the stations within `radius` metres (50-3000, `ST_DWithin`), nearest first, each with `available_bikes`, `low` (fewer than `threshold` bikes), `in_zone` (within `zone` metres, default 40) and `favourite` (its id is in `ids`). Bike numbers are refreshed from the public Dublin Bikes GBFS feed at most once a minute (`live: true` when that worked). The response is never cached, and the position is not stored or logged.

**Walking route.** The route uses OSRM's foot profile at `routing.openstreetmap.de` (no key; override with `OSRM_FOOT_URL`). If it fails, the answer has `"source": "straight_line"`, the PostGIS distance and a 5 km/h time. Minutes are always distance at 5 km/h.

**Index use.** Every `within_metres` search first filters with `&&` (bounding box) on the raw 4326 column so the GIST index is used, then `ST_DWithin` on the UTM transform for the exact metre test.

### Live availability and trends (Part 5)

| What | Request |
|---|---|
| Hexagon heatmap of current availability | `GET /api/stations/heatmap/?cell=300` (`cell` = hexagon edge in metres, 150-1500; 400 otherwise). Each feature has `stations`, `bikes`, `free_stands`, `stands`, `share` (bikes / (bikes + free stands)); the collection has `cell_m` and `updated_at`. |
| City-wide busiest times | `GET /api/stations/busiest/` |
| One station's busiest times | `GET /api/stations/<id>/busiest/` |

The busiest-times answer has `hours` (24 rows of `hour`, `avg_bikes`, `avg_stands`, `samples`, Dublin time), `collecting_since`, `last_snapshot`, `runs`, `days`, `hours_with_data`, and `busiest_hour` / `quietest_hour` (fewest / most bikes left, only once 3 or more hours have data). City-wide totals add up all stations in one run first, then average the runs in each hour. Stations in `/api/stations/` now also carry `available_stands` and `live_updated_at`.

**Recorder.** `python manage.py record_bikes` reads the public GBFS `station_status.json` (no key), updates every station and stores one `StationSnapshot` per station. On the VM the `recorder` service in `compose.prod.yaml` runs `record_bikes --loop --interval 300` (every 5 minutes; a failed run is logged and retried next time), snapshots older than 90 days are deleted, and the web container plus `load_data` refresh the numbers once on every deploy (`--no-snapshot`).

**Login throttle.** `dashboard/throttle.py` stores failures in the database (so both gunicorn workers share the count). Behind Caddy (`TRUST_PROXY_HEADERS=True`, production only) the client IP is the right-most `X-Forwarded-For` entry, which Caddy sets itself; anywhere else `REMOTE_ADDR` is used, so a client cannot choose its own IP.

**Production settings.** `DEBUG` is off unless `DEBUG=True` is set (only `compose.yaml` does). There is no fallback `SECRET_KEY`: Django refuses to start without one. CORS allows any origin only in development; in production only origins listed in `CORS_ALLOWED_ORIGINS` (none by default, the site and API share one origin).

## Cordova Android app

The same live site can also be installed as a native Android app. `cordova/` is an Apache Cordova 13 wrapper (app id `ie.tudublin.dublinbike`) with a small local page that asks for location permission, checks the server is reachable, then opens https://20.250.99.120.sslip.io. The map, API and login all run on the server, so site updates appear in the app without rebuilding.

The debug APK (`DublinBike-debug.apk`) is built with `cordova/build.sh` and is submitted separately, not stored in this repo (see `cordova/.gitignore`). How to install it on a phone, and how to rebuild it, is in `cordova/README.md`. iPhone users can still use the PWA ("Add to Home Screen").

## Known limits

- Bike counts are at most about 5 minutes old (the recorder), and bike alerts refresh them at most once a minute. If the feed is down the last numbers stay.
- Busiest times started collecting on 6 December 2026, so the averages are based on a few days at most and will change a lot. The heatmap shows current availability only, not history.
- The walking route needs the free OSRM service. If it is down you get a straight-line estimate, which is shorter than the real walk.
- Stop-to-route matching is spatial (a route line within 20 m of the stop), because the stop data has no stop-to-route table.
- Dublin Bikes stations are on streets, so "stations inside a park" is usually empty. "Within 200 m of a park" is the useful search.
- Some parks, including St Stephen's Green, have no cycle lane drawn through them in OpenStreetMap.
- One station in the Dublin Bikes feed has no name. The loader uses its address instead.
- The installable app on a phone needs the public HTTPS address. Map tiles still come from OpenStreetMap, so they can be blank offline.

## Credits

- The Docker setup, Leaflet page layout, and nearby-search pattern come from the Week 5 and Week 6 lab exercises for this module.
- Station data: [Dublin Bikes GBFS feed](https://data.gov.ie/dataset/dublinbikes-api), Dublin City Council / Smart Dublin, Creative Commons Attribution 4.0.
- Cycle lanes and parks: © OpenStreetMap contributors, via the Overpass API. Data is available under the [Open Database Licence](https://www.openstreetmap.org/copyright).
- Map tiles: © OpenStreetMap contributors.
