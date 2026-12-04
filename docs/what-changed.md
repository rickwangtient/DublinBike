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
- The service worker cache is `dublin-bike-v5`.
