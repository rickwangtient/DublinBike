// Part 4. Spatial tools for the map page. Loaded after the main script in index.html, so it can use
// `map`, the layers and helpers defined there (fetchJson, setStatus, setResultsMode, clearSearch,
// fitResult, formatDistance, escapeHtml, isPhone, myFavourites, resultStations, parksLayer ...).
//
//  1. Bus stops in every location search (map tap, nearest to me, park)  -> /api/bus-stops/nearby/, near_park
//  2. Walking route and time to a station                                -> /api/route/
//  3. Draw an area (polygon, circle, corridor + buffer)                  -> POST /api/area-search/
//  4. Bike alerts: geofence + low-bike threshold, opt in and stoppable   -> /api/stations/geofence/
//
// Locations are only sent to those API calls. Nothing is stored in the browser or on the server.
(function () {
    'use strict';

    const PURPLE = '#c2410c';   // Part 5 palette: results, drawn areas and routes use the warm accent

    // ---------- Shared: toasts (in-app alerts) ----------
    const toasts = document.getElementById('toasts');

    /** Show a short message over the map. It closes itself after `ms` (0 keeps it until closed). */
    function toast(text, kind, ms) {
        const box = document.createElement('div');
        box.className = `app-toast app-toast-${kind || 'info'}`;
        box.setAttribute('role', kind === 'alert' ? 'alert' : 'status');
        const message = document.createElement('span');
        message.textContent = text;
        const close = document.createElement('button');
        close.type = 'button';
        close.className = 'btn-close';
        close.setAttribute('aria-label', 'Dismiss');
        close.addEventListener('click', () => box.remove());
        box.append(message, close);
        toasts.appendChild(box);
        while (toasts.children.length > 3) toasts.firstElementChild.remove();
        if (ms !== 0) setTimeout(() => box.remove(), ms || 9000);
    }
    window.dbToast = toast;

    // ---------- 1. Bus stops in location results ----------
    // Accent-ringed stops so they stand out from the result stations and the grey stop layer.
    const resultStops = L.geoJSON(null, {
        pointToLayer: (feature, latlng) => L.circleMarker(latlng, {
            radius: 7, color: '#c2410c', weight: 3, fillColor: '#334155', fillOpacity: 1
        }),
        onEachFeature: (feature, layer) => layer.bindPopup(() => stopPopup(feature))
    }).addTo(map);

    function routesText(routes) {
        if (!routes || !routes.length) return '';
        const shown = routes.slice(0, 6).join(', ');
        return routes.length > 6 ? `${shown} +${routes.length - 6}` : shown;
    }

    function stopPopup(feature) {
        const p = feature.properties;
        const routes = p.routes && p.routes.length ? `<br>Routes: ${escapeHtml(p.routes.join(', '))}` : '';
        const distance = p.distance_m != null ? `<br>${formatDistance(p.distance_m)} away` : '';
        return `<strong>${escapeHtml(p.name)}</strong><br>Bus stop ${escapeHtml(p.stop_id || '')}${routes}${distance}`;
    }

    function flyToStop(feature) {
        const [lng, lat] = feature.geometry.coordinates;
        if (window.dbSheet && isPhone() && window.dbSheet.get() !== 'collapsed') window.dbSheet.set('collapsed');
        map.flyTo([lat, lng], 17);
        const open = () => resultStops.eachLayer((layer) => { if (layer.feature.id === feature.id) layer.openPopup(); });
        map.once('moveend', open);
    }

    /** Compact "Bus stops" section of the results view: name, distance, routes. Top 5. */
    function showStopList(features) {
        const list = document.getElementById('stop-results');
        list.replaceChildren();
        resultStops.addData({ type: 'FeatureCollection', features });
        resultStops.bringToFront();
        document.getElementById('stops-heading').hidden = !features.length;
        features.slice(0, 5).forEach((feature) => {
            const p = feature.properties;
            const item = document.createElement('li');
            const button = document.createElement('button');
            button.type = 'button';
            button.className = 'result-row';
            const top = document.createElement('span');
            top.className = 'result-top';
            const name = document.createElement('span');
            name.className = 'result-name';
            name.textContent = p.name;
            const dist = document.createElement('span');
            dist.className = 'result-dist';
            dist.textContent = formatDistance(p.distance_m);
            top.append(name, dist);
            const meta = document.createElement('span');
            meta.className = 'result-meta';
            const routes = routesText(p.routes);
            meta.textContent = routes ? `Routes ${routes}` : `Stop ${p.stop_id || ''}`;
            button.append(top, meta);
            button.setAttribute('aria-label', `Bus stop ${p.name}, ${[formatDistance(p.distance_m), routes && `routes ${routes}`].filter(Boolean).join(', ')}. Show on the map`);
            button.addEventListener('click', () => flyToStop(feature));
            item.appendChild(button);
            list.appendChild(item);
        });
    }
    window.showStopList = showStopList;

    // ---------- 2. Walking route ----------
    // The start point is the last place the user searched from (GPS, tap or map centre).
    let origin = null;
    window.setOrigin = (lat, lng, label) => { origin = { lat, lng, label }; };
    const routeLayer = L.layerGroup().addTo(map);

    function currentPosition() {
        return new Promise((resolve, reject) => {
            if (!navigator.geolocation) { reject(new Error('no geolocation')); return; }
            navigator.geolocation.getCurrentPosition(
                (pos) => resolve({ lat: pos.coords.latitude, lng: pos.coords.longitude, label: 'your location' }),
                reject, { enableHighAccuracy: true, timeout: 10000, maximumAge: 30000 });
        });
    }

    /** Draw the walking route from the current origin to a station and show distance and minutes. */
    async function walkToStation(stationId, stationName) {
        let start = origin;
        if (!start) {
            try {
                start = await currentPosition();
            } catch (error) {
                const c = map.getCenter();
                start = { lat: c.lat, lng: c.lng, label: 'the map centre' };
                toast('Your location is not available, so the route starts at the map centre.', 'info');
            }
            origin = start;
        }
        map.closePopup();
        let data;
        try {
            data = await fetchJson(`/api/route/?lat=${start.lat}&lng=${start.lng}&station=${encodeURIComponent(stationId)}`);
        } catch (error) {
            toast(error.message || 'The route could not be found.', 'alert');
            return;
        }
        routeLayer.clearLayers();
        const line = L.geoJSON(data.geometry, {
            style: { color: PURPLE, weight: 6, opacity: 0.85, dashArray: data.source === 'osrm' ? null : '8 10' }
        }).addTo(routeLayer);
        L.circleMarker([start.lat, start.lng], { radius: 7, color: '#fff', weight: 2, fillColor: PURPLE, fillOpacity: 1 })
            .bindPopup(`Start: ${escapeHtml(start.label)}`).addTo(routeLayer);
        const name = (data.station && data.station.name) || stationName || 'the station';
        if (!resultsMode) setResultsMode(true, 'Walking route');
        document.getElementById('route-text').textContent = `${data.duration_min} min walk · ${formatDistance(data.distance_m)} to ${name}`;
        document.getElementById('route-source').textContent = data.source === 'osrm'
            ? `Walking route from ${start.label} by OSRM (routing.openstreetmap.de), at about 5 km/h.`
            : `Routing service unavailable: straight line from ${start.label} (${formatDistance(data.straight_line_m)}) at about 5 km/h. The real walk is longer.`;
        document.getElementById('route-summary').hidden = false;
        if (window.dbSheet && isPhone()) window.dbSheet.set('results');
        fitResult(line.getBounds(), 17);
    }
    window.walkToStation = walkToStation;

    function clearRoute() {
        routeLayer.clearLayers();
        document.getElementById('route-summary').hidden = true;
    }
    document.getElementById('route-clear').addEventListener('click', clearRoute);

    // ---------- 3. Draw an area ----------
    const areaLayer = L.featureGroup().addTo(map);
    let drawShape = null;
    const SHAPES = { polygon: 'Polygon', circle: 'Circle', line: 'Line' };
    const HINTS = {
        Polygon: 'Tap the map to add corners. Tap the first corner or Finish to search.',
        Circle: 'Tap the centre, then tap again to set the size.',
        Line: 'Tap along your route. Finish searches a corridor around it.'
    };
    const drawBar = document.getElementById('draw-bar');
    const areaError = (text) => { document.getElementById('area-error').textContent = text || ''; };

    map.pm.setGlobalOptions({
        snappable: false,
        templineStyle: { color: PURPLE }, hintlineStyle: { color: PURPLE, dashArray: '5 5' },
        pathOptions: { color: PURPLE, weight: 3, fillOpacity: 0.12 }
    });

    // Geoman's drawing handles are Leaflet markers with role="button" but no name. Give them one so
    // screen readers (and axe) know what they are while a shape is being drawn.
    new MutationObserver(() => {
        map.getContainer().querySelectorAll('.marker-icon:not([aria-label])').forEach((el) => {
            el.setAttribute('aria-label', el.classList.contains('cursor-marker') ? 'Drawing cursor' : 'Shape corner');
        });
    }).observe(map.getPanes().markerPane, { childList: true });

    function startDraw(shape) {
        areaError('');
        clearSearch();
        drawShape = shape;
        map.pm.enableDraw(shape, { finishOn: null, continueDrawing: false });
        document.getElementById('draw-hint').textContent = HINTS[shape];
        document.getElementById('draw-finish').hidden = shape === 'Circle';
        drawBar.hidden = false;
        map.getContainer().classList.add('is-drawing');   // stop stops, stations and clusters swallowing the taps
        // Get the sheet out of the way so the whole map can be drawn on.
        if (window.dbSheet && isPhone()) window.dbSheet.set('collapsed');
    }

    function stopDraw() {
        map.pm.disableDraw();
        drawShape = null;
        drawBar.hidden = true;
        map.getContainer().classList.remove('is-drawing');
    }

    Object.keys(SHAPES).forEach((key) => {
        document.getElementById(`draw-${key}`).addEventListener('click', () => startDraw(SHAPES[key]));
    });
    document.getElementById('draw-cancel').addEventListener('click', stopDraw);
    document.getElementById('draw-finish').addEventListener('click', () => {
        const draw = drawShape && map.pm.Draw[drawShape];
        // Geoman finishes a polygon on the first corner; this button does the same for touch screens.
        if (draw && draw._layer && draw._layer.getLatLngs().length >= (drawShape === 'Line' ? 2 : 3)) draw._finishShape();
        else document.getElementById('draw-hint').textContent = drawShape === 'Line' ? 'Add at least 2 points first.' : 'Add at least 3 corners first.';
    });
    document.addEventListener('keydown', (event) => { if (event.key === 'Escape' && drawShape) stopDraw(); });

    map.on('pm:create', (event) => {
        const shape = event.shape;
        const layer = event.layer;
        stopDraw();
        map.removeLayer(layer);   // redrawn below from the request, so the map shows exactly what was searched
        let buffer = Math.max(0, Number(document.getElementById('area-buffer').value) || 0);
        let geometry;
        if (shape === 'Circle') {
            // A circle is sent as its centre plus a buffer = radius. PostGIS draws the circle with ST_Buffer.
            const c = layer.getLatLng();
            geometry = { type: 'Point', coordinates: [c.lng, c.lat] };
            buffer += layer.getRadius();
        } else {
            geometry = layer.toGeoJSON().geometry;
            if (shape === 'Line') buffer = Math.max(buffer, 100);
        }
        searchArea(geometry, Math.round(buffer), layer).catch((error) => areaError(error.message));
    });

    /** POST the drawn geometry to /api/area-search/ and show counts, lists and highlights. */
    async function searchArea(geometry, buffer, drawnLayer) {
        const data = await fetchJson('/api/area-search/', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ geometry, buffer_m: buffer })
        });
        clearSearch(true);
        // What PostGIS searched (after the buffer), plus the original line or polygon dashed inside it.
        const outline = L.geoJSON(data.area, { style: { color: PURPLE, weight: 3, fillColor: PURPLE, fillOpacity: 0.1 } }).addTo(areaLayer);
        if (drawnLayer && geometry.type !== 'Point' && buffer > 0) {
            L.geoJSON(geometry, { style: { color: PURPLE, weight: 2, dashArray: '6 6', fillOpacity: 0 } }).addTo(areaLayer);
        }
        // stations and bus_stops are GeoJSON FeatureCollections (the same serializers as the rest of the API).
        resultStations.addData(data.stations);
        resultStations.bringToFront();
        showStationList(data.stations.features, 5);
        showStopList(data.bus_stops.features);
        const parkIds = new Set(data.parks.map((park) => park.id));
        parksLayer.eachLayer((layer) => {
            if (parkIds.has(layer.feature.id)) layer.setStyle({ color: '#14532d', weight: 3, fillColor: '#22c55e', fillOpacity: 0.5 });
        });
        const parks = document.getElementById('area-parks');
        parks.textContent = data.parks.length ? `Parks: ${data.parks.map((park) => park.name).join(', ')}` : '';
        parks.hidden = !data.parks.length;
        const n = data.counts;
        const plural = (count, word, many) => `${count} ${count === 1 ? word : (many || word + 's')}`;
        const km2 = data.area_m2 >= 100000 ? `${(data.area_m2 / 1e6).toFixed(2)} km²` : `${Math.round(data.area_m2).toLocaleString()} m²`;
        setStatus(
            `${plural(n.stations, 'station')} · ${plural(n.bikes, 'bike')} · ${plural(n.free_stands, 'free stand')} · ` +
            `${plural(n.bus_stops, 'bus stop')} (${plural(n.bus_routes, 'route')}) · ${plural(n.parks, 'park')} · ${km2}` +
            (buffer ? ` · ${buffer} m buffer` : ''),
            'In your area'
        );
        if (window.dbSheet && isPhone()) window.dbSheet.set('results');
        fitResult(outline.getBounds(), 17);
    }
    window.searchArea = searchArea;

    // Called from clearSearch() in index.html: removes everything Part 4 added to a result.
    window.clearPart4Results = function () {
        resultStops.clearLayers();
        areaLayer.clearLayers();
        clearRoute();
        document.getElementById('stop-results').replaceChildren();
        document.getElementById('stops-heading').hidden = true;
        const parks = document.getElementById('area-parks');
        parks.hidden = true;
        parks.textContent = '';
    };

    // ---------- 4. Bike alerts (geofence) ----------
    const fence = {
        on: false, watchId: null, timer: null, pos: null, lastChecked: null, first: true,
        inZone: new Set(), low: new Set(), layer: L.layerGroup().addTo(map)
    };
    const alertButton = document.getElementById('alert-toggle');
    const alertStatus = (text) => { document.getElementById('alert-status').textContent = text || ''; };

    /** In-app toast, plus a system notification when the user turned that on and allowed it. */
    function bikeAlert(text) {
        toast(text, 'alert', 12000);
        if (!document.getElementById('alert-notify').checked || !('Notification' in window) || Notification.permission !== 'granted') return;
        const options = { body: text, icon: '/static/icons/icon-192.png', tag: 'dublin-bike-alert' };
        // Phones only show notifications through the service worker.
        if (navigator.serviceWorker && navigator.serviceWorker.controller) {
            navigator.serviceWorker.ready.then((reg) => reg.showNotification('Dublin Bikes', options)).catch(() => {});
        } else {
            try { new Notification('Dublin Bikes', options); } catch (error) { /* not allowed here */ }
        }
    }

    function metresBetween(a, b) {
        return map.distance([a.lat, a.lng], [b.lat, b.lng]);
    }

    function drawFence(radius) {
        fence.layer.clearLayers();
        if (!fence.pos) return;
        L.circle([fence.pos.lat, fence.pos.lng], { radius, color: '#0f766e', weight: 2, dashArray: '6 6', fillOpacity: 0.05, interactive: false }).addTo(fence.layer);
        L.circleMarker([fence.pos.lat, fence.pos.lng], { radius: 6, color: '#fff', weight: 2, fillColor: '#0f766e', fillOpacity: 1 })
            .bindPopup('Bike alerts are watching around here').addTo(fence.layer);
    }

    /** Ask /api/stations/geofence/ about the stations around the watched point and raise new alerts. */
    async function checkFence() {
        if (!fence.on || !fence.pos) return;
        const radius = Number(document.getElementById('alert-radius').value);
        const threshold = Math.max(1, Math.min(40, Number(document.getElementById('alert-threshold').value) || 3));
        const ids = [...myFavourites.keys()].join(',');
        fence.lastChecked = { ...fence.pos };
        let data;
        try {
            data = await fetchJson(`/api/stations/geofence/?lat=${fence.pos.lat}&lng=${fence.pos.lng}&radius=${radius}&threshold=${threshold}${ids ? `&ids=${ids}` : ''}`);
        } catch (error) {
            alertStatus(`Could not check the stations (${error.message}). Still trying every 30 seconds.`);
            return;
        }
        drawFence(radius);
        const lowNow = data.stations.filter((s) => s.low);
        lowNow.forEach((s) => {
            L.circleMarker([s.lat, s.lng], { radius: 13, color: '#b91c1c', weight: 3, fill: false, interactive: false }).addTo(fence.layer);
        });
        // Entering a station's zone (40 m): alert once per visit.
        data.stations.forEach((s) => {
            if (s.in_zone && !fence.inZone.has(s.id)) bikeAlert(`You are at ${s.name}: ${s.available_bikes} bike${s.available_bikes === 1 ? '' : 's'}, ${Math.max(0, s.bike_stands - s.available_bikes)} free stands.`);
        });
        fence.inZone = new Set(data.in_zone);
        // Low bikes: the first check sums up, later checks alert only for stations that newly dropped.
        const newLow = lowNow.filter((s) => !fence.low.has(s.id));
        const star = (s) => (s.favourite ? '★ ' : '');
        if (fence.first && newLow.length) {
            bikeAlert(`${newLow.length} station${newLow.length === 1 ? '' : 's'} within ${formatDistance(radius)} ${newLow.length === 1 ? 'has' : 'have'} fewer than ${threshold} bikes: ` +
                newLow.slice(0, 3).map((s) => `${star(s)}${s.name} (${s.available_bikes})`).join(', ') + (newLow.length > 3 ? '…' : ''));
        } else {
            newLow.forEach((s) => bikeAlert(`${star(s)}${s.name} is low on bikes: ${s.available_bikes} left (under ${threshold}).`));
        }
        fence.low = new Set(data.low);
        fence.first = false;
        const time = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
        alertStatus(`On. ${data.stations.length} station${data.stations.length === 1 ? '' : 's'} within ${formatDistance(radius)}, ${lowNow.length} low${data.live ? ', live numbers' : ''}. Checked ${time}.`);
    }

    function onPosition(lat, lng) {
        fence.pos = { lat, lng };
        origin = { lat, lng, label: document.getElementById('alert-where').value === 'gps' ? 'your location' : 'the alert point' };
        // Re-check straight away after moving 25 m; otherwise the 30 s timer keeps the numbers fresh.
        if (!fence.lastChecked || metresBetween(fence.pos, fence.lastChecked) > 25) checkFence();
    }

    function startAlerts() {
        const where = document.getElementById('alert-where').value;
        if (document.getElementById('alert-notify').checked && 'Notification' in window && Notification.permission === 'default') {
            Notification.requestPermission().catch(() => {});
        }
        Object.assign(fence, { on: true, first: true, inZone: new Set(), low: new Set(), lastChecked: null, pos: null });
        alertButton.textContent = 'Stop alerts';
        alertButton.setAttribute('aria-pressed', 'true');
        alertButton.classList.replace('btn-success', 'btn-danger');
        if (where === 'gps') {
            if (!navigator.geolocation) { stopAlerts('This browser cannot read your location. Choose the centre of the map instead.'); return; }
            alertStatus('Waiting for your location…');
            fence.watchId = navigator.geolocation.watchPosition(
                (pos) => onPosition(pos.coords.latitude, pos.coords.longitude),
                (error) => {
                    if (error.code === 1) stopAlerts('Location permission was denied. Choose the centre of the map instead, or allow location and try again.');
                    else alertStatus('Your location is not available right now. Still trying…');
                },
                { enableHighAccuracy: true, maximumAge: 15000, timeout: 20000 }
            );
        } else {
            const c = map.getCenter();
            onPosition(c.lat, c.lng);
        }
        fence.timer = setInterval(checkFence, 30000);
    }

    function stopAlerts(message) {
        if (fence.watchId != null) navigator.geolocation.clearWatch(fence.watchId);
        clearInterval(fence.timer);
        Object.assign(fence, { on: false, watchId: null, timer: null, pos: null });
        fence.layer.clearLayers();
        alertButton.textContent = 'Start alerts';
        alertButton.setAttribute('aria-pressed', 'false');
        alertButton.classList.replace('btn-danger', 'btn-success');
        alertStatus(message || 'Alerts are off. Your location is no longer being watched.');
    }

    alertButton.addEventListener('click', () => (fence.on ? stopAlerts() : startAlerts()));
    // Changing the radius or threshold while on re-checks with the new values.
    ['alert-radius', 'alert-threshold'].forEach((id) => document.getElementById(id).addEventListener('change', () => {
        if (fence.on) { fence.first = true; fence.low = new Set(); checkFence(); }
    }));
    window.dbAlerts = { start: startAlerts, stop: stopAlerts, check: checkFence, state: fence };
})();
