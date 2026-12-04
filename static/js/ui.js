// Part 3 UI polish: dark-mode toggle, phone bottom sheet, and the account area of the navbar.
// Loaded at the end of <body> by base.html. Plain JS, no build step.
(function () {
    'use strict';
    var THEME_KEY = 'dublinbike-theme';
    var root = document.documentElement;

    // ---------- Dark mode ----------
    // base.html sets data-bs-theme before first paint (saved choice, else the OS setting). This adds the toggle.
    function currentTheme() { return root.getAttribute('data-bs-theme') === 'dark' ? 'dark' : 'light'; }
    function applyTheme(theme) {
        root.setAttribute('data-bs-theme', theme);
        var meta = document.querySelector('meta[name="theme-color"]');
        if (meta) meta.setAttribute('content', theme === 'dark' ? '#0f3d2a' : '#146c43');
        var button = document.getElementById('theme-toggle');
        if (button) {
            var dark = theme === 'dark';
            button.setAttribute('aria-pressed', String(dark));
            button.setAttribute('aria-label', dark ? 'Dark mode on. Switch to light mode' : 'Light mode on. Switch to dark mode');
            button.querySelector('[data-icon]').textContent = dark ? '☀️' : '🌙';
        }
    }
    var themeButton = document.getElementById('theme-toggle');
    if (themeButton) {
        themeButton.addEventListener('click', function () {
            var next = currentTheme() === 'dark' ? 'light' : 'dark';
            try { localStorage.setItem(THEME_KEY, next); } catch (e) { /* private mode: still works for this visit */ }
            applyTheme(next);
        });
    }
    applyTheme(currentTheme());
    // With no saved choice, follow the OS when it changes.
    if (window.matchMedia) {
        window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', function (event) {
            var saved = null;
            try { saved = localStorage.getItem(THEME_KEY); } catch (e) { /* ignore */ }
            if (!saved) applyTheme(event.matches ? 'dark' : 'light');
        });
    }

    // ---------- Account area (login state) ----------
    // The page HTML is the same for everyone (so the service worker can cache it safely).
    // Login state comes from /api/me/, which is never cached.
    function csrfCookie() {
        var match = document.cookie.match(/(?:^|; )csrftoken=([^;]+)/);
        return match ? decodeURIComponent(match[1]) : '';
    }
    window.dbCsrf = csrfCookie;
    var loginLink = document.getElementById('nav-login');
    var logoutForm = document.getElementById('nav-logout');
    window.dbMe = fetch('/api/me/', { credentials: 'same-origin', cache: 'no-store' })
        .then(function (response) { if (!response.ok) throw new Error('me'); return response.json(); })
        .catch(function () { return { authenticated: false, offline: true, username: '' }; })
        .then(function (me) {
            window.dbUser = me;
            if (me.authenticated && logoutForm) {
                logoutForm.hidden = false;
                logoutForm.querySelector('.nav-username').textContent = me.username;
                if (loginLink) loginLink.hidden = true;
            } else if (loginLink) {
                loginLink.hidden = false;
            }
            return me;
        });
    if (logoutForm) {
        logoutForm.addEventListener('submit', function () {
            logoutForm.querySelector('[name=csrfmiddlewaretoken]').value = csrfCookie();
        });
    }

    // ---------- Tabs (Bikes / Transport / Places) ----------
    // Standard tab pattern: tablist > tab + tabpanel, arrow keys / Home / End move between tabs,
    // and the last tab is remembered for this browser session (sessionStorage).
    var TAB_KEY = 'dublinbike-tab';
    var tabs = Array.prototype.slice.call(document.querySelectorAll('.panel-tab'));
    function showTab(name, moveFocus) {
        var found = false;
        tabs.forEach(function (tab) {
            var on = tab.dataset.tab === name;
            found = found || on;
            tab.setAttribute('aria-selected', String(on));
            tab.tabIndex = on ? 0 : -1;
            var panelEl = document.getElementById(tab.getAttribute('aria-controls'));
            if (panelEl) panelEl.hidden = !on;
            if (on && moveFocus) tab.focus();
        });
        if (found) { try { sessionStorage.setItem(TAB_KEY, name); } catch (e) { /* ignore */ } }
        return found;
    }
    if (tabs.length) {
        var tablist = document.querySelector('[role=tablist]');
        tablist.addEventListener('click', function (event) {
            var tab = event.target.closest('.panel-tab');
            if (tab) showTab(tab.dataset.tab, false);
        });
        tablist.addEventListener('keydown', function (event) {
            var index = tabs.indexOf(document.activeElement);
            if (index < 0) return;
            var next = null;
            if (event.key === 'ArrowRight') next = (index + 1) % tabs.length;
            else if (event.key === 'ArrowLeft') next = (index - 1 + tabs.length) % tabs.length;
            else if (event.key === 'Home') next = 0;
            else if (event.key === 'End') next = tabs.length - 1;
            if (next === null) return;
            event.preventDefault();
            showTab(tabs[next].dataset.tab, true);
        });
        var saved = null;
        try { saved = sessionStorage.getItem(TAB_KEY); } catch (e) { /* ignore */ }
        showTab(saved || 'bikes', false);
        window.dbTabs = {
            show: function (name) { showTab(name, false); },
            focusSelected: function () { var t = tabs.filter(function (x) { return x.getAttribute('aria-selected') === 'true'; })[0]; if (t) t.focus({ preventScroll: true }); }
        };
    }

    // ---------- Phone bottom sheet ----------
    var panel = document.getElementById('panel');
    var handle = document.getElementById('sheet-handle');
    var body = document.getElementById('panel-body');
    if (!panel || !handle || !body) return;

    var phone = window.matchMedia('(max-width: 767.98px)');
    var STATES = ['collapsed', 'half', 'expanded'];
    var state = 'collapsed';
    var navHeight = function () { var nav = document.querySelector('.app-navbar'); return nav ? nav.offsetHeight : 60; };
    var PEEK = 76;

    function heights() {
        var vh = window.innerHeight;
        // "results" fits the short results list (header + up to 8 compact rows), never taller than 62% of the screen.
        var rv = document.getElementById('results-view');
        var wanted = rv && !rv.hidden ? PEEK + rv.scrollHeight + 24 : Math.round(vh * 0.42);
        return {
            collapsed: PEEK,
            half: Math.round(vh * 0.42),
            expanded: Math.round((vh - navHeight()) * 0.86),
            results: Math.min(Math.max(wanted, PEEK + 140), Math.round(vh * 0.62))
        };
    }
    function setHeight(px) { root.style.setProperty('--sheet-h', px + 'px'); }

    // The collapsed sheet hides its controls from keyboard and screen readers (inert) so Tab does not enter hidden fields.
    function setState(next) {
        if (!phone.matches) return;
        state = next;
        panel.dataset.sheet = next;
        setHeight(heights()[next]);
        handle.setAttribute('aria-expanded', String(next !== 'collapsed'));
        body.inert = next === 'collapsed';
        var hint = handle.querySelector('.sheet-hint');
        if (hint) hint.textContent = next === 'collapsed' ? 'Tap or drag up for layers, search and favourites' : 'Tap or drag to resize';
    }
    // From "results" a tap goes down to collapsed so the map can be seen.
    function cycle() { setState(state === 'results' ? 'collapsed' : STATES[(STATES.indexOf(state) + 1) % STATES.length]); }
    window.dbSheet = { set: setState, get: function () { return state; } };

    function syncMode() {
        if (phone.matches) {
            setState(state);
        } else {
            // Desktop: side panel, no sheet properties.
            root.style.removeProperty('--sheet-h');
            body.inert = false;
            handle.removeAttribute('aria-expanded');
        }
    }
    phone.addEventListener('change', syncMode);
    window.addEventListener('resize', function () { if (phone.matches) setState(state); });

    // Drag the header to resize. Short movement counts as a tap.
    var drag = null, suppressClick = false;
    handle.addEventListener('pointerdown', function (event) {
        if (!phone.matches) return;
        drag = { y: event.clientY, h: heights()[state], lastY: event.clientY, lastT: event.timeStamp, v: 0, moved: false };
        handle.setPointerCapture(event.pointerId);
    });
    handle.addEventListener('pointermove', function (event) {
        if (!drag) return;
        var delta = drag.y - event.clientY;
        if (Math.abs(delta) > 6) drag.moved = true;
        if (!drag.moved) return;
        panel.classList.add('is-dragging');
        var dt = Math.max(event.timeStamp - drag.lastT, 1);
        drag.v = (drag.lastY - event.clientY) / dt;       // px per ms, positive = moving up
        drag.lastY = event.clientY; drag.lastT = event.timeStamp;
        var h = heights();
        setHeight(Math.min(h.expanded, Math.max(h.collapsed, drag.h + delta)));
    });
    function endDrag(event) {
        if (!drag) return;
        var wasMoved = drag.moved;
        panel.classList.remove('is-dragging');
        if (wasMoved) {
            suppressClick = true;
            setTimeout(function () { suppressClick = false; }, 350);
            var h = heights();
            var current = parseFloat(getComputedStyle(root).getPropertyValue('--sheet-h')) || h[state];
            var projected = current + drag.v * 180;       // a flick carries on a little
            var best = 'collapsed';
            STATES.forEach(function (name) { if (Math.abs(h[name] - projected) < Math.abs(h[best] - projected)) best = name; });
            setState(best);
        }
        drag = null;
    }
    handle.addEventListener('pointerup', endDrag);
    handle.addEventListener('pointercancel', endDrag);
    handle.addEventListener('click', function () { if (!suppressClick) cycle(); });
    handle.addEventListener('keydown', function (event) {
        var at = state === 'results' ? 1 : STATES.indexOf(state);
        if (event.key === 'ArrowUp') { event.preventDefault(); setState(STATES[Math.min(at + 1, 2)]); }
        if (event.key === 'ArrowDown') { event.preventDefault(); setState(STATES[Math.max(at - 1, 0)]); }
    });

    // Open the sheet a little when a search produces results or an error, so the answer is not hidden.
    var reveal = function () { if (phone.matches && state === 'collapsed') setState('half'); };
    var results = document.getElementById('search-results');
    var status = document.getElementById('search-status');
    if (results) new MutationObserver(function () { if (results.children.length) reveal(); }).observe(results, { childList: true });
    if (status) new MutationObserver(function () { if (status.textContent.trim()) reveal(); }).observe(status, { childList: true, characterData: true, subtree: true });
    // "Save favourite" in a popup focuses a form field inside the sheet. Open it first (capture phase, before the page's own handler).
    document.addEventListener('click', function (event) {
        if (event.target.closest && event.target.closest('.save-station')) {
            if (window.dbTabs) window.dbTabs.show('bikes');
            var notes = document.getElementById('station-notes');
            if (notes) notes.open = true;
            if (phone.matches) setState('expanded');
        }
    }, true);

    syncMode();
})();
