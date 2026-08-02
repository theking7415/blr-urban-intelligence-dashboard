// API_BASE comes from js/config.js, loaded first on every page.

const content = document.getElementById("ward-content");
const legend = document.getElementById("score-legend");

function showError(message) {
  content.innerHTML = `<p class="ward-page__error">${message} <a href="map.html">Back to map →</a></p>`;
  legend.hidden = true;
}

// Generic score card: label, headline score with a coloured bar, and a detail
// line — shared shape for both Accessibility categories and Governance metrics
// so the two breakdown sections look identical.
function scoreCard(label, score, detail) {
  const color = colorForAccessibilityScore(score);
  return `
    <div class="category-card">
      <div class="category-card__head">
        <span class="category-card__label">${label}</span>
        <span class="category-card__score">${score.toFixed(0)}</span>
      </div>
      <div class="category-card__bar-track">
        <div class="category-card__bar-fill" style="width:${score}%; background:${color}"></div>
      </div>
      <p class="category-card__detail">${detail}</p>
    </div>
  `;
}

// One category card: label, headline score with a coloured bar, and the raw
// counts/rate behind it — nothing about the score is hidden.
function renderCategoryCard(cat) {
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
  return scoreCard(cat.label, cat.score, detail);
}

// Governance's three sub-metrics aren't array-shaped from the API (they're
// named fields: resolution/volume/trend), so build the same {label, score,
// detail} shape by hand rather than looping like the accessibility categories.
function governanceMetricCards(governance) {
  const { resolution, volume, trend } = governance;
  const scoreable = resolution.total_complaints - resolution.excluded_complaints;
  const resolutionDetail = `${resolution.resolved_complaints} of ${scoreable} scoreable complaints resolved
    (${(resolution.resolution_rate * 100).toFixed(1)}%). ${resolution.excluded_complaints} rejected/non-relevant
    complaints excluded from scoring.`;

  const volumeDetail = `${volume.complaints_per_10k.toFixed(1)} complaints per 10,000 residents in this ward —
    fewer is better.`;

  const pct = trend.trend_delta_pct;
  const direction = pct > 0.5 ? "up" : pct < -0.5 ? "down" : "flat";
  const trendDetail = direction === "flat"
    ? `${trend.recent_complaints} complaints in the last 6 months, about the same as the previous 6
       (${trend.prior_complaints}).`
    : `${trend.recent_complaints} complaints in the last 6 months vs ${trend.prior_complaints} in the previous 6
       — ${direction} ${Math.abs(pct).toFixed(0)}% (${direction === "down" ? "improving" : "more strain"}).`;

  return [
    scoreCard("Resolution rate", resolution.score, resolutionDetail),
    scoreCard("Complaint volume", volume.score, volumeDetail),
    scoreCard("Trend", trend.score, trendDetail),
  ].join("");
}

// Livability hero: a normal score-hero badge if the ward has a score, or the
// same muted placeholder as Governance for the wards it can't be computed
// for — Livability is only defined where both components exist (see
// scripts/compute_livability.py).
function livabilityHero(livability) {
  if (!livability) {
    return `
      <div class="score-hero score-hero--muted">
        <div class="score-hero__badge score-hero__badge--muted">—</div>
        <div>
          <p class="score-hero__label">Livability Score</p>
          <p class="score-hero__note">Needs both Accessibility and Governance scores, and this ward has no
            Governance score (see below).</p>
        </div>
      </div>
    `;
  }
  const color = colorForAccessibilityScore(livability.livability_score);
  return `
    <div class="score-hero score-hero--headline">
      <div class="score-hero__badge" style="background:${color}">${livability.livability_score.toFixed(0)}</div>
      <div>
        <p class="score-hero__label">Livability Score</p>
        <p class="score-hero__note">A simple average of this ward's Accessibility and Governance scores — a
          quick first read, never the last word. See both components alongside it.</p>
      </div>
    </div>
  `;
}

// Governance hero: a normal score-hero badge if the ward has a score, or a
// muted placeholder (same dashed treatment as the roadmap note) for the small
// number of wards with no grievance records under this name — see CLAUDE.md.
function governanceHero(governance) {
  if (!governance) {
    return `
      <div class="score-hero score-hero--muted">
        <div class="score-hero__badge score-hero__badge--muted">—</div>
        <div>
          <p class="score-hero__label">Governance Score</p>
          <p class="score-hero__note">No grievance records are matched to this ward by name, so it isn't scored.</p>
        </div>
      </div>
    `;
  }
  const color = colorForAccessibilityScore(governance.governance_score);
  return `
    <div class="score-hero">
      <div class="score-hero__badge" style="background:${color}">${governance.governance_score.toFixed(0)}</div>
      <div>
        <p class="score-hero__label">Governance Score</p>
        <p class="score-hero__note">How well BBMP handles complaints from this ward — resolution rate, complaint
          volume per capita, and the 6-month trend. See the breakdown below.</p>
      </div>
    </div>
  `;
}

function render(wardFeature, accessibility, governance, livability) {
  const props = wardFeature.properties;
  const population = Math.round(props.POP_TOTAL).toLocaleString("en-IN");
  const accColor = colorForAccessibilityScore(accessibility.accessibility_score);
  const categoryCards = accessibility.categories.map(renderCategoryCard).join("");
  const governanceSection = governance
    ? `
      <h2 class="section-heading">Governance breakdown</h2>
      <div class="category-grid">${governanceMetricCards(governance)}</div>
    `
    : "";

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

    <!-- Livability is never shown on its own — its two components sit
         right beside it (README § Livability Score). -->
    ${livabilityHero(livability)}

    <div class="score-hero-grid">
      <div class="score-hero">
        <div class="score-hero__badge" style="background:${accColor}">${accessibility.accessibility_score.toFixed(0)}</div>
        <div>
          <p class="score-hero__label">Accessibility Score</p>
          <p class="score-hero__note">How easy it is to reach schools, hospitals, transport, and parks from this
            ward, normalised by population.</p>
        </div>
      </div>
      ${governanceHero(governance)}
    </div>

    <h2 class="section-heading">Accessibility breakdown</h2>
    <div class="category-grid">${categoryCards}</div>

    ${governanceSection}

    <div class="modules-note">
      <strong>Coming in later phases:</strong> the AI Assistant, Foresight risk flags, and Recommendation Engine
      placements — see the project README for the full roadmap.
    </div>
  `;
  legend.innerHTML = buildScoreLegendHTML("Score colour key");
  legend.hidden = false;
}

// fetch JSON with a hard timeout so a backend that is up but slow to respond
// doesn't leave the page hanging on "Loading…" indefinitely.
async function fetchWithTimeout(url, timeoutMs = 12000) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    return await fetch(url, { signal: controller.signal });
  } finally {
    clearTimeout(timer);
  }
}

async function fetchJSON(url, timeoutMs = 12000) {
  const res = await fetchWithTimeout(url, timeoutMs);
  if (!res.ok) throw new Error(`${url} returned ${res.status}`);
  return await res.json();
}

// A 404 here is expected (a few wards have no matching grievance records —
// see CLAUDE.md), so it resolves to null instead of failing the whole page.
async function fetchGovernanceOrNull(wardNo) {
  const res = await fetchWithTimeout(`${API_BASE}/api/governance/${wardNo}`);
  if (res.status === 404) return null;
  if (!res.ok) throw new Error(`/api/governance/${wardNo} returned ${res.status}`);
  return await res.json();
}

// Same 404-tolerant shape as fetchGovernanceOrNull — Livability is only
// defined for wards with both components (see scripts/compute_livability.py).
async function fetchLivabilityOrNull(wardNo) {
  const res = await fetchWithTimeout(`${API_BASE}/api/livability/${wardNo}`);
  if (res.status === 404) return null;
  if (!res.ok) throw new Error(`/api/livability/${wardNo} returned ${res.status}`);
  return await res.json();
}

async function loadWard(wardNo) {
  try {
    const [wardFeature, accessibility, governance, livability] = await Promise.all([
      fetchJSON(`${API_BASE}/api/wards/${wardNo}`),
      fetchJSON(`${API_BASE}/api/accessibility/${wardNo}`),
      fetchGovernanceOrNull(wardNo),
      fetchLivabilityOrNull(wardNo),
    ]);
    render(wardFeature, accessibility, governance, livability);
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
