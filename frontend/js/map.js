// API_BASE comes from js/config.js, loaded first on every page.

const map = L.map("map", { zoomControl: true }).setView([12.9716, 77.5946], 11);

// Base (foundation) style — the default view, no score colouring.
const wardStyle = {
  color: "#a9a69d",
  weight: 1,
  fillColor: "#e4e1da",
  fillOpacity: 0.85,
};

const wardHoverStyle = {
  color: "#c1521f",
  weight: 2,
  fillOpacity: 0.95,
};

// Score-based colouring ramp (ACCESSIBILITY_RAMP / colorForAccessibilityScore)
// comes from js/colors.js, shared with the ward deep-dive page.

// Selectable score layers. `null` field = the plain base view.
// Accessibility (overall) opens by default; Foundation is still reachable as a
// plain, un-scored option. (Livability, an Accessibility/Responsiveness average,
// was the default until it was removed on 2026-11-22 as too simplistic.)
//
// `ramp: "risk"` marks the Foresight layers, the only ones where a HIGH value
// is BAD. They colour off the separate purple ramp in colors.js rather than
// the orange score ramp, so "dark" never means "good" on one layer and "bad"
// on the next.
const METRICS = [
  { key: "base", label: "Foundation (no score)", field: null },
  { key: "accessibility", label: "Accessibility (overall)", field: "accessibility_score", group: "Accessibility" },
  { key: "schools", label: "Schools", field: "schools_score" },
  { key: "public_hospitals", label: "Public hospitals", field: "public_hospitals_score" },
  { key: "private_hospitals", label: "Private hospitals", field: "private_hospitals_score" },
  { key: "parks", label: "Parks", field: "parks_score" },
  { key: "transport", label: "Transport", field: "transport_score" },
  { key: "responsiveness", label: "Responsiveness (overall)", field: "responsiveness_score", group: "Responsiveness" },
  { key: "backlog", label: "Complaint backlog", field: "backlog_score" },
  { key: "volume", label: "Complaint volume", field: "volume_score" },
  { key: "trend", label: "Complaint trend", field: "trend_score" },
  { key: "foresight", label: "Infrastructure risk", field: "infrastructure_risk", group: "Foresight", ramp: "risk" },
  { key: "growth", label: "Expected growth", field: "growth_pressure", ramp: "risk" },
  { key: "erosion", label: "Strain from growth", field: "service_erosion_score", ramp: "risk" },
];

// Colour + legend for a metric, picked off its ramp. Keeps every ramp-aware
// branch in one place instead of scattering `metric.ramp === "risk"` checks
// through styleForWard, updateLegend and the ward panel.
function colorForMetric(metric, value) {
  return metric.ramp === "risk" ? colorForRiskScore(value) : colorForAccessibilityScore(value);
}

let currentMetric = METRICS.find((m) => m.key === "accessibility"); // the default layer
let scoresByWard = {}; // ward_no -> merged { accessibility_score, ..., responsiveness_score, ... }
let wardLayer = null;

// Style a ward for the currently-selected metric.
function styleForWard(feature) {
  if (!currentMetric.field) return wardStyle;
  const scores = scoresByWard[feature.properties.WARD_NO];
  const value = scores ? scores[currentMetric.field] : null;
  if (value == null) {
    // No score for this ward — render muted so it reads as "no data".
    return { color: "#c9c6bf", weight: 1, fillColor: "#eeece7", fillOpacity: 0.5 };
  }
  return {
    color: "#ffffff",
    weight: 1,
    fillColor: colorForMetric(currentMetric, value),
    fillOpacity: 0.85,
  };
}

const panel = document.getElementById("ward-panel");
const panelContent = document.getElementById("ward-panel-content");
document.getElementById("ward-panel-close").addEventListener("click", () => {
  panel.classList.add("ward-panel--hidden");
});

function showWardPanel(props) {
  const population = Math.round(props.POP_TOTAL).toLocaleString("en-IN");
  const scores = scoresByWard[props.WARD_NO];
  let scoreBlock = "";
  if (scores && scores.accessibility_score != null) {
    scoreBlock += `
      <dt>Accessibility</dt><dd>${scores.accessibility_score.toFixed(1)} / 100</dd>
      <dt class="ward-panel__sub">· Schools</dt><dd>${scores.schools_score.toFixed(0)}</dd>
      <dt class="ward-panel__sub">· Public hospitals</dt><dd>${scores.public_hospitals_score.toFixed(0)}</dd>
      <dt class="ward-panel__sub">· Private hospitals</dt><dd>${scores.private_hospitals_score.toFixed(0)}</dd>
      <dt class="ward-panel__sub">· Parks</dt><dd>${scores.parks_score.toFixed(0)}</dd>
      <dt class="ward-panel__sub">· Transport</dt><dd>${scores.transport_score.toFixed(0)}</dd>
    `;
  }
  if (scores && scores.responsiveness_score != null) {
    scoreBlock += `
      <dt>Responsiveness</dt><dd>${scores.responsiveness_score.toFixed(1)} / 100</dd>
      <dt class="ward-panel__sub">· Complaint backlog</dt><dd>${scores.backlog_score.toFixed(0)}</dd>
      <dt class="ward-panel__sub">· Complaint volume</dt><dd>${scores.volume_score.toFixed(0)}</dd>
      <dt class="ward-panel__sub">· Complaint trend</dt><dd>${scores.trend_score.toFixed(0)}</dd>
    `;
  }
  if (scores && scores.infrastructure_risk != null) {
    // Higher is worse here, unlike every block above it, so the band name is
    // shown next to the number rather than leaving the reader to guess which
    // direction is good.
    scoreBlock += `
      <dt>Infrastructure risk</dt><dd>${scores.infrastructure_risk.toFixed(1)} / 100 · ${scores.risk_band}</dd>
      <dt class="ward-panel__sub">· Expected growth</dt><dd>${scores.growth_pressure.toFixed(0)}</dd>
      <dt class="ward-panel__sub">· Strain from growth</dt><dd>${scores.service_erosion_score.toFixed(0)}</dd>
    `;
  }
  panelContent.innerHTML = `
    <h2>${props.WARD_NAME}</h2>
    <p class="ward-panel__meta">Ward ${props.WARD_NO} · ${props.ASS_CONST1} constituency</p>
    <dl>
      <dt>Population</dt><dd>${population}</dd>
      <dt>Area</dt><dd>${props.AREA_SQ_KM} sq km</dd>
      <dt>Reservation</dt><dd>${props.RESERVATIO}</dd>
      ${scoreBlock}
    </dl>
    <a class="ward-panel__profile-link" href="ward.html?ward=${props.WARD_NO}">View full ward profile →</a>
  `;
  panel.classList.remove("ward-panel--hidden");
}

function onEachWard(feature, layer) {
  layer.on({
    mouseover: (e) => e.target.setStyle(wardHoverStyle),
    mouseout: (e) => e.target.setStyle(styleForWard(feature)),
    click: (e) => {
      showWardPanel(feature.properties);
      map.fitBounds(e.target.getBounds(), { maxZoom: 14 });
    },
  });
  layer.bindTooltip(feature.properties.WARD_NAME, { sticky: true });
}

// Re-colour every ward for the newly-selected metric and refresh the legend.
function selectMetric(metric) {
  currentMetric = metric;
  if (wardLayer) wardLayer.setStyle(styleForWard);
  updateLegend();
  document.querySelectorAll(".layer-toggle__option").forEach((el) => {
    el.classList.toggle("layer-toggle__option--active", el.dataset.key === metric.key);
  });
}

// --- Layer toggle control (top-left) ---
const layerControl = L.control({ position: "topleft" });
layerControl.onAdd = function () {
  const div = L.DomUtil.create("div", "layer-toggle");
  div.innerHTML =
    `<div class="layer-toggle__heading">Map layer</div>` +
    METRICS.map(
      (m) =>
        (m.group ? `<div class="layer-toggle__group">${m.group}</div>` : "") +
        `<button type="button" class="layer-toggle__option${
          m.key === currentMetric.key ? " layer-toggle__option--active" : ""
        }" data-key="${m.key}">${m.label}</button>`
    ).join("");
  L.DomEvent.disableClickPropagation(div);
  div.querySelectorAll(".layer-toggle__option").forEach((btn) => {
    btn.addEventListener("click", () => {
      const metric = METRICS.find((m) => m.key === btn.dataset.key);
      selectMetric(metric);
    });
  });
  return div;
};

// --- Legend control (bottom-right), only shown for score layers ---
// Content built by the shared buildScoreLegendHTML (js/colors.js) so the map,
// ward, and compare pages all render an identical key for the same ramp.
// Lives in the TOP-right corner container alongside the Recommendation
// Engine panel (recommend.js), not bottom-right. Leaflet's corners are
// independent containers, so a bottom-right legend and a top-right panel had
// no idea the other existed — once recommendations filled the panel, it grew
// straight down underneath the legend. Sharing one container lets map.css
// lay them out as a single column (panel on top, legend pinned to the
// bottom) where the panel only ever gets the space the legend leaves it.
const legendControl = L.control({ position: "topright" });
legendControl.onAdd = function () {
  this._div = L.DomUtil.create("div", "score-legend");
  return this._div;
};
function updateLegend() {
  const div = legendControl._div;
  if (!div) return;
  if (!currentMetric.field) {
    div.style.display = "none";
    return;
  }
  div.style.display = "block";
  div.innerHTML =
    currentMetric.ramp === "risk"
      ? buildRiskLegendHTML(currentMetric.label)
      : buildScoreLegendHTML(currentMetric.label);
}

// --- Status overlay (loading / error) so the map is never a silent blank ---
const statusEl = document.getElementById("map-status");
const statusText = document.getElementById("map-status-text");
const statusRetry = document.getElementById("map-status-retry");

function showStatus(message, { error = false, retry = false } = {}) {
  statusText.textContent = message;
  statusEl.classList.remove("map-status--hidden");
  statusEl.classList.toggle("map-status--error", error);
  statusRetry.hidden = !retry;
}
function hideStatus() {
  statusEl.classList.add("map-status--hidden");
}
statusRetry.addEventListener("click", loadMapData);

// fetch JSON with a hard timeout — a backend that is up but slow to respond
// (e.g. still starting) would otherwise leave the page hanging indefinitely.
async function fetchJSON(url, timeoutMs = 8000) {
  if (url.startsWith(API_BASE)) await backendReady(); // see config.js
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const res = await fetch(url, { signal: controller.signal });
    if (!res.ok) throw new Error(`${url} returned ${res.status}`);
    return await res.json();
  } finally {
    clearTimeout(timer);
  }
}

const delay = (ms) => new Promise((r) => setTimeout(r, ms));

// Ward boundaries come from a static copy next to this page
// (frontend/data/wards.geojson, built by scripts/build_frontend_data.py from
// the same loader as /api/wards), so the largest response on the site is
// served by the frontend host, not the backend. Falls back to the API if the
// static file is missing.
async function fetchWardBoundaries() {
  try {
    return await fetchJSON("data/wards.geojson");
  } catch (e) {
    return fetchJSON(`${API_BASE}/api/wards`);
  }
}

// --- Load boundaries + scores together, then render ---
// The backend can be slow to start on a memory-pressured machine (compiled libs
// paging in from swap), so auto-retry for a while before surfacing a manual
// Retry, rather than failing the moment the first attempt doesn't connect.
async function loadMapData() {
  const MAX_ATTEMPTS = 5;
  for (let attempt = 1; attempt <= MAX_ATTEMPTS; attempt++) {
    showStatus(attempt === 1 ? "Loading ward data…" : `Loading ward data… (attempt ${attempt}/${MAX_ATTEMPTS})`);
    try {
      const [geojson, accessibility, responsiveness, foresight] = await Promise.all([
        fetchWardBoundaries(),
        fetchJSON(`${API_BASE}/api/accessibility`),
        fetchJSON(`${API_BASE}/api/responsiveness`),
        fetchJSON(`${API_BASE}/api/foresight`),
      ]);
      // Merge accessibility + responsiveness + foresight rows per ward so
      // styleForWard/showWardPanel can read any metric's field off one
      // lookup. Not every ward has a responsiveness row (see
      // backend/data.py load_responsiveness()), so this can produce ward entries
      // with only accessibility fields set.
      scoresByWard = {};
      for (const s of accessibility) scoresByWard[s.ward_no] = { ...scoresByWard[s.ward_no], ...s };
      for (const s of responsiveness) scoresByWard[s.ward_no] = { ...scoresByWard[s.ward_no], ...s };
      for (const s of foresight) scoresByWard[s.ward_no] = { ...scoresByWard[s.ward_no], ...s };
      if (wardLayer) {
        wardLayer.remove();
      } else {
        layerControl.addTo(map);
        legendControl.addTo(map);
      }
      wardLayer = L.geoJSON(geojson, {
        style: styleForWard,
        onEachFeature: onEachWard,
      }).addTo(map);
      updateLegend();
      hideStatus();
      return;
    } catch (err) {
      console.error(`Map data load attempt ${attempt} failed:`, err);
      if (attempt < MAX_ATTEMPTS) await delay(2500);
    }
  }
  showStatus(
    `Couldn't reach the backend at ${API_BASE}. Make sure it's running (uvicorn backend.app:app), then retry.`,
    { error: true, retry: true }
  );
}

loadMapData();
