// API_BASE comes from js/config.js, loaded first on every page.

const content = document.getElementById("ward-content");
const legend = document.getElementById("score-legend");

function showError(message) {
  content.innerHTML = `<p class="ward-page__error">${message} <a href="map.html">Back to map →</a></p>`;
  legend.hidden = true;
}

// One category card: label, headline score with a coloured bar, and the raw
// counts/rate behind it — nothing about the score is hidden.
function renderCategoryCard(cat) {
  const color = colorForAccessibilityScore(cat.score);
  let detail;
  if (cat.category === "transport") {
    const bus = cat.modes.bus_stops;
    const metro = cat.modes.metro_stations;
    detail = `${cat.within} within the ward, ${cat.nearby} more nearby (catchment buffer).
      Bus stops: ${bus.score.toFixed(0)}/100 (${bus.within} within, ${bus.nearby} nearby).
      Metro stations: ${metro.score.toFixed(0)}/100 (${metro.within} within, ${metro.nearby} nearby).`;
  } else {
    detail = `${cat.within} within the ward, ${cat.nearby} more nearby (catchment buffer) —
      ${cat.per_10k.toFixed(1)} per 10,000 residents.`;
  }
  return `
    <div class="category-card">
      <div class="category-card__head">
        <span class="category-card__label">${cat.label}</span>
        <span class="category-card__score">${cat.score.toFixed(0)}</span>
      </div>
      <div class="category-card__bar-track">
        <div class="category-card__bar-fill" style="width:${cat.score}%; background:${color}"></div>
      </div>
      <p class="category-card__detail">${detail}</p>
    </div>
  `;
}

function render(wardFeature, accessibility) {
  const props = wardFeature.properties;
  const population = Math.round(props.POP_TOTAL).toLocaleString("en-IN");
  const heroColor = colorForAccessibilityScore(accessibility.accessibility_score);
  const categoryCards = accessibility.categories.map(renderCategoryCard).join("");

  content.innerHTML = `
    <div class="ward-header">
      <h1>${props.WARD_NAME}</h1>
      <p class="ward-header__meta">Ward ${props.WARD_NO} · ${props.ASS_CONST1} constituency</p>
    </div>

    <dl class="ward-meta">
      <dt>Population</dt><dd>${population}</dd>
      <dt>Area</dt><dd>${props.AREA_SQ_KM} sq km</dd>
      <dt>Reservation</dt><dd>${props.RESERVATIO}</dd>
    </dl>

    <div class="score-hero">
      <div class="score-hero__badge" style="background:${heroColor}">${accessibility.accessibility_score.toFixed(0)}</div>
      <div>
        <p class="score-hero__label">Accessibility Score</p>
        <p class="score-hero__note">How easy it is to reach schools, hospitals, transport, and parks from this
          ward, normalised by population. See the breakdown below for how each category contributes.</p>
      </div>
    </div>

    <div class="category-grid">${categoryCards}</div>

    <div class="modules-note">
      <strong>Coming in later phases:</strong> Governance Score (Phase 3, from 5 years of grievance data)
      and the blended Livability Score will appear on this page once built — see the project README for the
      full roadmap.
    </div>
  `;
  legend.innerHTML = buildScoreLegendHTML("Score colour key");
  legend.hidden = false;
}

// fetch JSON with a hard timeout so a backend that is up but slow to respond
// doesn't leave the page hanging on "Loading…" indefinitely.
async function fetchJSON(url, timeoutMs = 12000) {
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

async function loadWard(wardNo) {
  try {
    const [wardFeature, accessibility] = await Promise.all([
      fetchJSON(`${API_BASE}/api/wards/${wardNo}`),
      fetchJSON(`${API_BASE}/api/accessibility/${wardNo}`),
    ]);
    render(wardFeature, accessibility);
  } catch (err) {
    console.error("Failed to load ward profile:", err);
    const reason = err.name === "AbortError"
      ? `The backend didn't respond in time.`
      : `Couldn't load Ward ${wardNo}.`;
    showError(`${reason} Make sure the backend is running (uvicorn backend.app:app).`);
  }
}

const wardNo = parseInt(new URLSearchParams(window.location.search).get("ward"), 10);
if (Number.isNaN(wardNo)) {
  showError("No ward selected.");
} else {
  loadWard(wardNo);
}
