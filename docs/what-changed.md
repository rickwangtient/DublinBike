# What changed for Part 2

Talk from this list on 8 December. The laptop site is still http://localhost:8000. The public site is the Azure address printed by `scripts/azure_up.sh`.

- Bus routes and stops are loaded once from the NTA timetable and stored in PostGIS. The map draws one line per route and clusters the stops.
- The route box filters those lines. An empty box shows every route.
- Live buses come from the NTA vehicle feed. Django calls it at most once a minute, keeps Dublin Bus numbers inside greater Dublin, and the map reads `/api/bus-vehicles/`.
- A map click counts stations, routes, and live buses near that point.
- On a phone the map is on top. `/manifest.webmanifest` and `/sw.js` let the browser install the site and open the last saved data offline.
- `compose.azure.yaml` and `Caddyfile` publish only ports 80 and 443. Postgres and pgAdmin stay on the private Docker network. After the demo, deallocate the VM.
