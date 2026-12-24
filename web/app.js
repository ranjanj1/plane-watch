/* Plane Watch — live map UI. Talks only to the local Flask API. */

const NM_TO_M = 1852;
const TRAIL_POINTS = 30;

const state = {
  home: { lat: 38.9989, lon: -84.6266, elev_ft: 900, label: "Home" },
  scanRadiusNm: 20,
  overheadRadiusNm: 3,
  pollSec: 5,
  planes: [],
  selectedHex: null,
  trails: new Map(),   // hex -> [[lat, lon], ...]
  picking: false,
  markers: new Map(),  // hex -> L.Marker
  view: { bearing: 135, width: 170, min_elev: 10, max_elev: 75 },
  visibleOnly: false
};

/* ------------------------------------------------------------- persistence

   Where you're standing is yours, not the server's. A hosted instance is
   shared between visitors, so saving "home" server-side would hand your spot
   to the next person. Keeping it in localStorage means your browser remembers
   your balcony - the exact bearing and width of the wedge you can actually
   see - and nobody else's view changes.                                     */

const STORE_KEY = "planewatch.home.v1";

function loadSaved() {
  try {
    const raw = localStorage.getItem(STORE_KEY);
    if (!raw) return null;
    const saved = JSON.parse(raw);
    if (typeof saved?.home?.lat !== "number" || typeof saved?.home?.lon !== "number") return null;
    return saved;
  } catch {
    return null;   // private browsing, disabled storage, or corrupt entry
  }
}

function persist() {
  try {
    localStorage.setItem(STORE_KEY, JSON.stringify({ home: state.home, view: state.view }));
  } catch { /* storage unavailable - the session still works, it just won't persist */ }
}

function forgetSaved() {
  try { localStorage.removeItem(STORE_KEY); } catch { /* nothing to do */ }
}

const $ = (id) => document.getElementById(id);

let map, homeMarker, scanCircle, overheadCircle, planeLayer, trailLayer, coneShape;

/* ---------------------------------------------------------------- helpers */

function altColor(alt) {
  if (alt === null || alt === undefined) return "var(--dim)";
  if (alt < 5000) return "var(--alt1)";
  if (alt < 10000) return "var(--alt2)";
  if (alt < 20000) return "var(--alt3)";
  return "var(--alt4)";
}

function fmtAlt(p) {
  if (p.on_ground) return "ground";
  if (p.alt_ft === null || p.alt_ft === undefined) return "—";
  return Math.round(p.alt_ft).toLocaleString() + " ft";
}

function fmtCpa(p) {
  if (p.cpa_nm === null || p.cpa_sec === null || p.cpa_sec === undefined) return "";
  if (p.cpa_sec === 0) return "passing now";
  const when = p.cpa_sec < 90 ? `${p.cpa_sec}s` : `${Math.round(p.cpa_sec / 60)} min`;
  return `${p.cpa_nm.toFixed(1)} nm in ${when}`;
}

function fmtLook(p) {
  if (p.elevation_deg === null || p.elevation_deg === undefined) return p.compass || "—";
  return `${p.compass} ${Math.round(p.elevation_deg)}°`;
}

function isOverhead(p) { return p.dist_nm <= state.overheadRadiusNm; }

function canSee(p) { return p.visible_now || p.visible_in_sec !== null; }

/** What the map and list should show, given the "visible only" toggle. */
function shownPlanes() {
  return state.visibleOnly ? state.planes.filter(canSee) : state.planes;
}

function seeLabel(p) {
  if (p.visible_now) return "in view";
  if (p.visible_in_sec !== null && p.visible_in_sec !== undefined) {
    return p.visible_in_sec < 90
      ? `in view in ${p.visible_in_sec}s`
      : `in view in ${Math.round(p.visible_in_sec / 60)} min`;
  }
  return "";
}

function planeName(p) {
  return p.flight_no || p.callsign || p.registration || p.hex.toUpperCase();
}

/* ------------------------------------------------------------------- map */

function planeIcon(p, selected) {
  const color = altColor(p.alt_ft);
  const rot = p.track_deg || 0;
  // Top-down aircraft silhouette, nose pointing up at rotation 0.
  const svg = `
    <svg width="26" height="26" viewBox="0 0 24 24" style="transform:rotate(${rot}deg)">
      <path d="M12 2 L13.4 9.2 L22 13.4 L22 15.2 L13.4 12.9 L13.4 18.4 L15.9 20.3
               L15.9 21.6 L12 20.6 L8.1 21.6 L8.1 20.3 L10.6 18.4 L10.6 12.9
               L2 15.2 L2 13.4 L10.6 9.2 Z" fill="${color}"/>
    </svg>`;
  const label = `<span class="plane-label">${planeName(p)}</span>`;
  return L.divIcon({
    className: `plane-icon${selected ? " selected" : ""}`,
    html: svg + label,
    iconSize: [26, 26],
    iconAnchor: [13, 13]
  });
}

/** Wedge outline for the sky you can actually see, as [lat, lon] pairs. */
function conePoints(lat, lon, radiusNm, bearing, width, steps = 32) {
  const pts = [[lat, lon]];
  const start = bearing - width / 2;
  const cosLat = Math.cos(lat * Math.PI / 180) || 1e-9;
  for (let i = 0; i <= steps; i++) {
    const b = (start + width * i / steps) * Math.PI / 180;
    pts.push([lat + (radiusNm * Math.cos(b)) / 60,
              lon + (radiusNm * Math.sin(b)) / (60 * cosLat)]);
  }
  pts.push([lat, lon]);
  return pts;
}

function drawCone() {
  const pts = conePoints(state.home.lat, state.home.lon,
                         state.scanRadiusNm, state.view.bearing, state.view.width);
  if (coneShape) { coneShape.setLatLngs(pts); return; }
  coneShape = L.polygon(pts, {
    color: "#35d07f", weight: 1.2, opacity: .55,
    fillColor: "#35d07f", fillOpacity: .09, interactive: false
  }).addTo(map);
  coneShape.bringToBack();
}

// The background is OpenFreeMap: free, no key. Its dark style keeps aircraft
// legible; OSM standard is far too bright. Its scripts are deferred, so they are
// only there once the page has parsed, and the planes show with or without them.
const pageParsed = new Promise((done) => addEventListener("DOMContentLoaded", done));

const MAP_CREDIT = '<a href="https://openfreemap.org" target="_blank">OpenFreeMap</a>'
  + ' &copy; <a href="https://openmaptiles.org/" target="_blank">OpenMapTiles</a>'
  + ' &copy; <a href="https://www.openstreetmap.org/copyright" target="_blank">OpenStreetMap</a>';

function drawBackground() {
  if (!L.maplibreGL) return;                      // its scripts didn't load
  const layer = L.maplibreGL({
    style: "https://tiles.openfreemap.org/styles/dark",
    attributionControl: { customAttribution: MAP_CREDIT }
  });
  try { layer.addTo(map); }
  catch { map.off(layer.getEvents(), layer); }    // no WebGL: plain background
}

function initMap() {
  map = L.map("map", { zoomControl: true, attributionControl: true })
        .setView([state.home.lat, state.home.lon], 10);

  pageParsed.then(drawBackground);

  trailLayer = L.layerGroup().addTo(map);
  planeLayer = L.layerGroup().addTo(map);

  homeMarker = L.marker([state.home.lat, state.home.lon], {
    draggable: true,
    icon: L.divIcon({ className: "home-icon", html: "🏠", iconSize: [24, 24], iconAnchor: [12, 12] })
  }).addTo(map);

  homeMarker.on("dragend", () => {
    const { lat, lng } = homeMarker.getLatLng();
    setHome(lat, lng, "Custom pin");
  });

  scanCircle = L.circle([state.home.lat, state.home.lon], {
    radius: state.scanRadiusNm * NM_TO_M,
    color: "#4ea8ff", weight: 1, opacity: .45, fill: false, dashArray: "5 7"
  }).addTo(map);

  overheadCircle = L.circle([state.home.lat, state.home.lon], {
    radius: state.overheadRadiusNm * NM_TO_M,
    color: "#ffcc4d", weight: 1.4, opacity: .7,
    fillColor: "#ffcc4d", fillOpacity: .07
  }).addTo(map);

  drawCone();

  map.on("click", (e) => {
    if (!state.picking) return;
    setHome(e.latlng.lat, e.latlng.lng, "Custom pin");
    stopPicking();
  });

  // The stacked mobile layout settles after Leaflet first measures its
  // container, which leaves the map centred on the wrong point. Re-measure
  // once the layout is final, and again whenever the pane changes size.
  const recenter = () => {
    map.invalidateSize({ animate: false });
    map.setView([state.home.lat, state.home.lon], map.getZoom(), { animate: false });
  };
  requestAnimationFrame(recenter);
  if (window.ResizeObserver) {
    let first = true;
    new ResizeObserver(() => {
      if (first) { first = false; return; }
      map.invalidateSize({ animate: false });
    }).observe(map.getContainer());
  }
  window.addEventListener("orientationchange", () => setTimeout(recenter, 250));
}

function setHome(lat, lon, label) {
  state.home.lat = lat;
  state.home.lon = lon;
  if (label) state.home.label = label;
  persist();
  homeMarker.setLatLng([lat, lon]);
  scanCircle.setLatLng([lat, lon]);
  overheadCircle.setLatLng([lat, lon]);
  drawCone();
  $("latInput").value = lat.toFixed(6);
  $("lonInput").value = lon.toFixed(6);
  $("locLabel").textContent = state.home.label;
  state.trails.clear();
  refresh();
}

/* --------------------------------------------------------------- rendering */

function renderMap() {
  planeLayer.clearLayers();
  trailLayer.clearLayers();
  state.markers.clear();

  for (const p of shownPlanes()) {
    const selected = p.hex === state.selectedHex;

    const trail = state.trails.get(p.hex);
    if (trail && trail.length > 1) {
      L.polyline(trail, {
        color: altColor(p.alt_ft), weight: selected ? 2.5 : 1.4,
        opacity: selected ? .85 : .38
      }).addTo(trailLayer);
    }

    const marker = L.marker([p.lat, p.lon], { icon: planeIcon(p, selected) })
      .addTo(planeLayer)
      .on("click", () => select(p.hex));
    state.markers.set(p.hex, marker);
  }
}

function renderList() {
  const list = $("planeList");
  const rows = shownPlanes();
  list.innerHTML = "";
  $("emptyState").hidden = rows.length > 0;
  if (!rows.length) {
    $("emptyState").textContent = state.visibleOnly
      ? "Nothing crossing your view right now."
      : "Nothing in range right now.";
    return;
  }

  for (const p of rows) {
    const li = document.createElement("li");
    li.className = "plane-row"
      + (p.hex === state.selectedHex ? " selected" : "")
      + (isOverhead(p) ? " overhead" : "")
      + (canSee(p) ? " can-see" : " invisible");
    li.onclick = () => select(p.hex, true);

    const see = seeLabel(p);
    const cpa = fmtCpa(p);
    li.innerHTML = `
      <div class="pr-flight">${planeName(p)}</div>
      <div class="pr-dist">${p.dist_nm.toFixed(1)} nm</div>
      <div class="pr-airline">${p.airline || ""}</div>
      <div class="pr-look">${fmtLook(p)}</div>
      <div class="pr-sub">
        <span>${fmtAlt(p)}</span>
        <span>${p.phase || ""}</span>
        ${see ? `<span class="pr-see">${see}</span>` : (cpa ? `<span class="cpa">${cpa}</span>` : "")}
      </div>`;
    list.appendChild(li);
  }
}

function renderDetail() {
  const p = state.planes.find((x) => x.hex === state.selectedHex);
  const panel = $("detail");
  if (!p) { panel.hidden = true; return; }
  panel.hidden = false;

  $("dAirline").textContent = p.airline || "Unknown operator";
  $("dFlight").textContent = [planeName(p), p.year ? `built ${p.year}` : ""]
    .filter(Boolean).join(" · ");
  $("dPhase").textContent = seeLabel(p) || p.phase || "—";

  $("dCompass").textContent = p.compass || "—";
  $("dNeedle").setAttribute("transform", `rotate(${p.bearing_deg || 0} 50 50)`);

  // Protractor: a ray swung up from the horizon by the elevation angle, so
  // "68°" reads as an actual amount of sky rather than a bare number.
  const hasElev = p.elevation_deg !== null && p.elevation_deg !== undefined;
  const elev = Math.max(0, Math.min(90, hasElev ? p.elevation_deg : 0));
  $("dElev").textContent = hasElev ? `${Math.round(elev)}°` : "—";

  const OX = 12, OY = 58, RAY = 94, ARC = 26;
  const rad = elev * Math.PI / 180;
  $("dRay").setAttribute("x2", (OX + RAY * Math.cos(rad)).toFixed(2));
  $("dRay").setAttribute("y2", (OY - RAY * Math.sin(rad)).toFixed(2));
  $("dArc").setAttribute("d",
    `M ${OX + ARC} ${OY} A ${ARC} ${ARC} 0 0 0 ` +
    `${(OX + ARC * Math.cos(rad)).toFixed(2)} ${(OY - ARC * Math.sin(rad)).toFixed(2)}`);

  $("dType").textContent = p.description || p.type_code || "—";
  $("dReg").textContent = p.registration || "—";
  $("dAlt").textContent = fmtAlt(p);
  $("dSpeed").textContent = p.gs_kt ? `${Math.round(p.gs_kt)} kt` : "—";
  $("dDist").textContent = `${p.dist_nm.toFixed(1)} nm`;
  $("dCpa").textContent = fmtCpa(p) || "—";
  const peak = $("dPeak");
  if (peak) {
    peak.textContent = p.visible_peak_elev !== null && p.visible_peak_elev !== undefined
      ? `${p.visible_peak_compass} ${Math.round(p.visible_peak_elev)}°`
      : "not in view";
  }

  const route = $("dRoute");
  route.hidden = !p.route_label;
  if (p.route_label) route.textContent = p.route_label;
}

function select(hex, pan) {
  state.selectedHex = state.selectedHex === hex ? null : hex;
  if (pan && state.selectedHex) {
    const p = state.planes.find((x) => x.hex === hex);
    if (p) map.panTo([p.lat, p.lon]);
  }
  renderMap(); renderList(); renderDetail();
}

/* ----------------------------------------------------------------- polling */

function setLive(ok, text) {
  $("liveDot").classList.toggle("stale", !ok);
  $("liveText").textContent = text;
}

async function refresh() {
  const { lat, lon, elev_ft } = state.home;
  const v = state.view;
  const url = `/api/planes?lat=${lat}&lon=${lon}`
            + `&radius=${state.scanRadiusNm}&elev_ft=${elev_ft}`
            + `&bearing=${v.bearing}&width=${v.width}`
            + `&min_elev=${v.min_elev}&max_elev=${v.max_elev}`;
  try {
    const resp = await fetch(url);
    const data = await resp.json();
    if (data.error) { setLive(false, "feed error"); return; }

    state.planes = data.planes;
    for (const p of state.planes) {
      const trail = state.trails.get(p.hex) || [];
      const last = trail[trail.length - 1];
      if (!last || last[0] !== p.lat || last[1] !== p.lon) trail.push([p.lat, p.lon]);
      if (trail.length > TRAIL_POINTS) trail.shift();
      state.trails.set(p.hex, trail);
    }
    // Forget aircraft that have left the scan area.
    const live = new Set(state.planes.map((p) => p.hex));
    for (const hex of [...state.trails.keys()]) if (!live.has(hex)) state.trails.delete(hex);

    $("countAll").textContent = state.planes.length;
    $("countOverhead").textContent = state.planes.filter(canSee).length;
    setLive(true, "live");

    renderMap(); renderList(); renderDetail();
  } catch (err) {
    setLive(false, "offline");
  }
}

/* -------------------------------------------------------- location picking */

function startPicking() {
  state.picking = true;
  $("pickBanner").hidden = false;
  map.getContainer().style.cursor = "crosshair";
}
function stopPicking() {
  state.picking = false;
  $("pickBanner").hidden = true;
  map.getContainer().style.cursor = "";
}

function openSheet() {
  $("locSheet").hidden = false;
  $("latInput").value = state.home.lat.toFixed(6);
  $("lonInput").value = state.home.lon.toFixed(6);
  $("saveNote").hidden = true;
  $("searchInput").focus();
  $("detail").hidden = true;   // the banner needs the top-right corner
  startPicking();
}

function useDeviceLocation() {
  if (!navigator.geolocation) return;
  const btn = $("gpsBtn");
  btn.textContent = "…";
  navigator.geolocation.getCurrentPosition(
    (pos) => {
      btn.textContent = "◎ Me";
      setHome(pos.coords.latitude, pos.coords.longitude, "My location");
      map.setView([pos.coords.latitude, pos.coords.longitude], 12);
    },
    () => { btn.textContent = "◎ Me"; $("searchInput").placeholder = "Location blocked — search instead"; },
    { enableHighAccuracy: true, timeout: 10000 }
  );
}
function closeSheet() { $("locSheet").hidden = true; stopPicking(); }

let searchTimer = null;
let searchSeq = 0;

function scheduleSearch() {
  clearTimeout(searchTimer);
  const q = $("searchInput").value.trim();
  if (q.length < 3) { $("searchResults").innerHTML = ""; return; }
  searchTimer = setTimeout(doSearch, 350);
}

async function doSearch() {
  const q = $("searchInput").value.trim();
  const box = $("searchResults");
  if (q.length < 3) return;
  // Responses can land out of order; only the newest query may paint.
  const seq = ++searchSeq;
  box.innerHTML = "<li class='dim'>Searching…</li>";
  try {
    const resp = await fetch(`/api/search?q=${encodeURIComponent(q)}`);
    const { results } = await resp.json();
    if (seq !== searchSeq) return;
    box.innerHTML = "";
    if (!results.length) { box.innerHTML = "<li class='dim'>No matches.</li>"; return; }
    for (const r of results) {
      const li = document.createElement("li");
      li.textContent = r.label;
      li.onclick = () => {
        setHome(r.lat, r.lon, r.label.split(",")[0]);
        map.setView([r.lat, r.lon], 11);
        box.innerHTML = "";
        $("searchInput").value = "";
      };
      box.appendChild(li);
    }
  } catch { box.innerHTML = "<li class='dim'>Search failed.</li>"; }
}

const CONE_FIELDS = { vBearing: "bearing", vWidth: "width",
                      vMinElev: "min_elev", vMaxElev: "max_elev" };

function syncConeInputs() {
  for (const [id, key] of Object.entries(CONE_FIELDS)) $(id).value = state.view[key];
  updateConeReadout();
}

function updateConeReadout() {
  const v = state.view;
  const half = v.width / 2;
  const from = ((v.bearing - half) % 360 + 360) % 360;
  const to = (v.bearing + half) % 360;
  $("coneReadout").textContent =
    `${Math.round(from)}° to ${Math.round(to)}°, ` +
    `${Math.round(v.min_elev)}°–${Math.round(v.max_elev)}° above the horizon`;
}

function onConeInput() {
  for (const [id, key] of Object.entries(CONE_FIELDS)) {
    const n = parseFloat($(id).value);
    if (!Number.isNaN(n)) state.view[key] = n;
  }
  updateConeReadout();
  drawCone();
  persist();
  refresh();
}

async function saveHome() {
  const lat = parseFloat($("latInput").value);
  const lon = parseFloat($("lonInput").value);
  if (Number.isNaN(lat) || Number.isNaN(lon)) return;
  setHome(lat, lon, state.home.label);
  const resp = await fetch("/api/home", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ lat, lon, elev_ft: state.home.elev_ft,
                           label: state.home.label, view: state.view })
  });
  persist();

  let serverNote = "";
  try {
    serverNote = (await resp.json()).note || "";
  } catch { /* hosted demos may not answer; the local save already happened */ }

  const note = $("saveNote");
  note.hidden = false;
  note.textContent = serverNote
    ? `Saved in this browser. ${serverNote}`
    : "Saved in this browser.";
}

/* -------------------------------------------------------------------- boot */

async function boot() {
  try {
    const cfg = await (await fetch("/api/config")).json();
    state.home = cfg.home;
    state.scanRadiusNm = cfg.scan_radius_nm;
    state.overheadRadiusNm = cfg.overhead_radius_nm;
    state.pollSec = cfg.poll_interval_sec || 5;
    if (cfg.view) state.view = cfg.view;
  } catch { /* fall back to the defaults in state */ }

  // Anything you set previously wins over the server's default.
  const saved = loadSaved();
  if (saved) {
    state.home = { ...state.home, ...saved.home };
    if (saved.view) state.view = { ...state.view, ...saved.view };
  }

  initMap();
  $("locLabel").textContent = state.home.label || "Home";
  $("radiusLabel").textContent = `${state.scanRadiusNm} nm`;

  $("locBtn").onclick = () => ($("locSheet").hidden ? openSheet() : closeSheet());
  $("locClose").onclick = closeSheet;
  syncConeInputs();
  for (const id of Object.keys(CONE_FIELDS)) $(id).addEventListener("input", onConeInput);

  $("visBtn").onclick = () => {
    state.visibleOnly = !state.visibleOnly;
    $("visBtn").classList.toggle("on", state.visibleOnly);
    renderMap(); renderList();
  };

  $("gpsBtn").onclick = useDeviceLocation;

  const resetBtn = $("resetBtn");
  if (resetBtn) {
    resetBtn.onclick = () => {
      forgetSaved();
      location.reload();   // simplest way back to the server's default
    };
  }
  $("searchInput").addEventListener("input", scheduleSearch);
  $("searchInput").addEventListener("keydown", (e) => {
    if (e.key === "Enter") { e.preventDefault(); clearTimeout(searchTimer); doSearch(); }
  });
  $("saveHome").onclick = saveHome;
  $("detailClose").onclick = () => select(state.selectedHex);

  await refresh();
  setInterval(refresh, state.pollSec * 1000);
}

boot();
