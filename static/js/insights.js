// Part 5. Availability insights on the map page (loaded after map-tools.js).
//  - Hexagon heatmap of current availability: /api/stations/heatmap/ (PostGIS ST_HexagonGrid, aggregated server-side).
//  - Busiest-times chart, city-wide or for one station: /api/stations/busiest/, /api/stations/<id>/busiest/.
//    Drawn as a small SVG bar chart (no chart library), with a data table for screen readers.
(function () {
    'use strict';

    // ---------- Heatmap ----------
    // Share of docks that hold a bike: red (empty) -> amber -> teal (full of bikes).
    const STOPS = [[0, [185, 28, 28]], [0.5, [245, 158, 11]], [1, [20, 184, 166]]];
    function shareColour(share) {
        if (share == null) return '#94a3b8';
        for (let i = 1; i < STOPS.length; i += 1) {
            const [t1, c1] = STOPS[i]; const [t0, c0] = STOPS[i - 1];
            if (share <= t1) {
                const k = (share - t0) / (t1 - t0);
                return `rgb(${c0.map((v, j) => Math.round(v + (c1[j] - v) * k)).join(',')})`;
            }
        }
        return 'rgb(20,184,166)';
    }

    const heatLayer = L.geoJSON(null, {
        style: (feature) => ({
            color: shareColour(feature.properties.share), weight: 1, opacity: 0.9,
            fillColor: shareColour(feature.properties.share), fillOpacity: 0.55
        }),
        onEachFeature: (feature, layer) => {
            const p = feature.properties;
            layer.bindPopup(`<strong>${p.stations} station${p.stations === 1 ? '' : 's'} in this hexagon</strong><br>` +
                `${p.bikes} bikes · ${p.free_stands} free stands<br>` +
                (p.share == null ? '' : `${Math.round(p.share * 100)}% of docks have a bike`));
        }
    });
    const heatSwitch = document.getElementById('show-heatmap');

    async function loadHeatmap() {
        const cell = map.getZoom() >= 15 ? 200 : 350;   // smaller hexagons when zoomed in
        const data = await fetchJson(`/api/stations/heatmap/?cell=${cell}`);
        heatLayer.clearLayers();
        heatLayer.addData(data);
        heatLayer.bringToBack();
    }
    window.refreshHeatmap = () => { if (map.hasLayer(heatLayer)) loadHeatmap().catch(() => {}); };
    heatSwitch.addEventListener('change', () => {
        if (heatSwitch.checked) { heatLayer.addTo(map); loadHeatmap().catch((e) => window.dbToast && dbToast(e.message, 'alert')); }
        else map.removeLayer(heatLayer);
    });
    map.on('zoomend', () => window.refreshHeatmap());

    // ---------- Busiest-times chart ----------
    const box = document.getElementById('chart-box');
    const fmtDate = (iso) => new Date(iso).toLocaleString('en-IE', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', timeZone: 'Europe/Dublin' });
    const hourLabel = (h) => `${String(h).padStart(2, '0')}:00`;

    /** 24 bars of average bikes per hour. Hours without data are shown as an empty dotted slot. */
    function barChart(hours, max, labelId) {
        const W = 336, H = 150, padL = 30, padB = 22, padT = 8;
        const bw = (W - padL) / 24;
        const nowHour = Number(new Date().toLocaleString('en-GB', { hour: '2-digit', hour12: false, timeZone: 'Europe/Dublin' }));
        const top = Math.max(1, max);
        const y = (v) => padT + (H - padT - padB) * (1 - v / top);
        const parts = [`<svg viewBox="0 0 ${W} ${H}" class="busy-chart" role="img" aria-labelledby="${labelId}">`];
        [0, 0.5, 1].forEach((k) => {
            const v = Math.round(top * k);
            parts.push(`<line x1="${padL}" x2="${W}" y1="${y(v)}" y2="${y(v)}" class="grid"/>`,
                `<text x="${padL - 4}" y="${y(v) + 4}" text-anchor="end" class="axis">${v}</text>`);
        });
        hours.forEach((h) => {
            const x = padL + h.hour * bw + 1.5;
            if (h.avg_bikes == null) {
                parts.push(`<rect x="${x}" y="${y(top * 0.04)}" width="${bw - 3}" height="${H - padB - y(top * 0.04)}" class="empty"/>`);
            } else {
                const cls = h.hour === nowHour ? 'bar now' : 'bar';
                parts.push(`<rect x="${x}" y="${y(h.avg_bikes)}" width="${bw - 3}" height="${Math.max(1, H - padB - y(h.avg_bikes))}" class="${cls}"><title>${hourLabel(h.hour)}: ${h.avg_bikes} bikes on average</title></rect>`);
            }
            if (h.hour % 3 === 0) parts.push(`<text x="${x + bw / 2}" y="${H - 6}" text-anchor="middle" class="axis">${String(h.hour).padStart(2, '0')}</text>`);
        });
        parts.push('</svg>');
        return parts.join('');
    }

    function renderChart(data, title) {
        const hours = data.hours;
        const max = Math.max(...hours.map((h) => h.avg_bikes || 0), data.station ? data.station.bike_stands : 0);
        const caption = document.getElementById('chart-caption');
        const filled = hours.filter((h) => h.avg_bikes != null);
        let summary;
        if (!filled.length) summary = 'No history recorded yet.';
        else if (data.busiest_hour == null) summary = `Only ${filled.length} hour${filled.length === 1 ? '' : 's'} of the day recorded so far, so there is no busiest time yet.`;
        else summary = `Busiest (fewest bikes left) around ${hourLabel(data.busiest_hour)}; most bikes around ${hourLabel(data.quietest_hour)}.`;
        caption.textContent = `${title}. Average ${data.scope === 'city' ? 'total bikes available across Dublin' : 'bikes available'} by hour of day (Dublin time). ${summary}`;
        caption.id = 'chart-caption';
        document.getElementById('chart-svg').innerHTML = barChart(hours, max, 'chart-caption');
        // Honest about how little history there is: collection started when the recorder was deployed.
        document.getElementById('chart-note').textContent = data.collecting_since
            ? `Collecting since ${fmtDate(data.collecting_since)} (${data.runs} recording${data.runs === 1 ? '' : 's'}, every 5 minutes). ` +
              (data.days < 7 ? 'With less than a week of data these averages will change a lot.' : '')
            : 'History collection has not started yet.';
        const body = document.querySelector('#chart-table tbody');
        body.replaceChildren();
        filled.forEach((h) => {
            const row = document.createElement('tr');
            [hourLabel(h.hour), h.avg_bikes, h.avg_stands, h.samples].forEach((v) => {
                const cell = document.createElement('td'); cell.textContent = v; row.appendChild(cell);
            });
            body.appendChild(row);
        });
        box.hidden = false;
    }

    async function showBusiest(stationId) {
        map.closePopup();
        const url = stationId ? `/api/stations/${stationId}/busiest/` : '/api/stations/busiest/';
        let data;
        try { data = await fetchJson(url); } catch (error) { if (window.dbToast) dbToast(error.message, 'alert'); return; }
        clearSearch(true);
        const title = stationId ? data.station.name : 'All Dublin Bikes stations';
        setResultsMode(true, stationId ? `Busiest times: ${data.station.name}` : 'Busiest times: Dublin');
        renderChart(data, title);
        statusEl.textContent = '';
        if (window.dbSheet && isPhone()) window.dbSheet.set('results');
    }
    window.showBusiest = showBusiest;
    document.getElementById('city-busiest').addEventListener('click', () => showBusiest(null));

    window.clearInsights = () => {
        box.hidden = true;
        document.getElementById('chart-svg').replaceChildren();
    };
})();
