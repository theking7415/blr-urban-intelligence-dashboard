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

// One category card: where the ward stands among all wards (plain lead),
// then the everyday figures behind the score next to the typical ward's.
// Wording lives in js/plain-language.js.
function renderCategoryCard(cat) {
  const lead = `<strong>${Plain.standing(cat.wards_better_served, cat.wards_total, cat.wards_worse_served)}</strong>`;
  let detail;
  if (cat.category === "transport") {
    const bus = cat.modes.bus_stops;
    const metro = cat.modes.metro_stations;
    detail = `${lead}<br>Buses (${bus.score.toFixed(0)}/100): ${Plain.accessAmounts("bus_stops", bus)}<br>
      Metro (${metro.score.toFixed(0)}/100): ${Plain.accessAmounts("metro_stations", metro)}`;
  } else {
    detail = `${lead} ${Plain.accessAmounts(cat.category, cat)}`;
  }
  return scoreCard(cat.label, cat.score, detail);
}

// Governance's three sub-metrics aren't array-shaped from the API (they're
// named fields: backlog/volume/trend), so build the same {label, score,
// detail} shape by hand rather than looping like the accessibility categories.
function governanceMetricCards(governance) {
  const { backlog, volume, trend } = governance;
  const backlogDetail = backlogPhrase(backlog);

  const per1k = (x) => (x / 10).toFixed(0);
  const volumeLead = volume.complaints_per_10k > volume.typical_complaints_per_10k * 1.15
    ? "More complaints than the typical ward."
    : volume.complaints_per_10k < volume.typical_complaints_per_10k * 0.87
      ? "Fewer complaints than the typical ward."
      : "About as many complaints as the typical ward.";
  const volumeDetail = `<strong>${volumeLead}</strong> ${formatCount(volume.total_complaints)} complaints since 2020,
    or ${per1k(volume.complaints_per_10k)} for every 1,000 residents (typical ward:
    ${per1k(volume.typical_complaints_per_10k)}). Fewer scores higher, but bear in mind a low count can also
    mean people here use BBMP's complaint channels less.`;

  const trendDetail = trendPhrase(trend);

  return [
    scoreCard("Complaint backlog", backlog.score, backlogDetail),
    scoreCard("Complaint volume", volume.score, volumeDetail),
    scoreCard("Complaint trend", trend.score, trendDetail),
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
        <p class="score-hero__note">How well complaints from this ward get dealt with: how many are still
          unresolved months later, how many people complain, and whether complaints are rising faster or
          slower than in the rest of the city. Higher is better. Details below.</p>
      </div>
    </div>
  `;
}

// --- Foresight (Phase 5) ---------------------------------------------------
// Risk uses its own purple ramp (higher = worse); the projected *accessibility*
// numbers inside the section stay on the orange score ramp, because a projected
// Accessibility Score is still an accessibility score and should read as the
// same kind of number as the one above it on the page.

// One category card showing today's score and what it falls to. Both bars sit
// in the same track so the gap between them IS the finding — the solid bar is
// the projection, and the pale remainder behind it is what growth takes away.
function projectionCard(cat) {
  const nowColor = colorForAccessibilityScore(cat.score);
  const projectedColor = colorForAccessibilityScore(cat.projected_score);
  return `
    <div class="category-card">
      <div class="category-card__head">
        <span class="category-card__label">${cat.label}</span>
        <span class="category-card__score">
          <span class="projection-card__now">${cat.score.toFixed(0)}</span>
          <span class="projection-card__arrow">→</span>${cat.projected_score.toFixed(0)}
        </span>
      </div>
      <div class="category-card__bar-track projection-card__bar-track">
        <div class="projection-card__bar-now" style="width:${cat.score}%; background:${nowColor}"></div>
        <div class="projection-card__bar-projected"
             style="width:${cat.projected_score}%; background:${projectedColor}"></div>
      </div>
      <p class="category-card__detail">
        ${cat.erosion < 0.05
          ? "Essentially unchanged under the projection."
          : `Would drop ${cat.erosion < 1.5 ? "about 1 point" : `${cat.erosion.toFixed(0)} points`}: the same facilities shared by more people.`}
      </p>
    </div>
  `;
}

// Flags + their plain-language explanations. Copy comes from js/foresight.js,
// shared so the map and this page can never describe a flag differently.
function foresightFlags(foresight) {
  if (!foresight.flags.length) {
    return `<p class="foresight-flags__none">${foresightNoFlagsNote(foresight)}</p>`;
  }
  const items = foresight.flags
    .map(
      (flag) => `
      <li class="foresight-flag">
        <span class="foresight-flag__label">${FORESIGHT_FLAG_LABELS[flag] || flag}</span>
        <p class="foresight-flag__detail">${foresightFlagExplanation(foresight, flag)}</p>
      </li>`
    )
    .join("");
  return `<ul class="foresight-flags">${items}</ul>`;
}

function foresightSection(foresight) {
  if (!foresight) return "";
  const color = colorForRiskScore(foresight.infrastructure_risk);
  const projectionCards = foresight.categories.map(projectionCard).join("");
  return `
    <h2 class="section-heading">Foresight — is this ward on track to fall behind?</h2>

    <div class="score-hero score-hero--risk">
      <div class="score-hero__badge"
           style="background:${color}; color:${textColorForBackground(color)}">
        ${foresight.infrastructure_risk.toFixed(0)}
      </div>
      <div>
        <p class="score-hero__label">
          Infrastructure Risk
          <span class="risk-band risk-band--${foresight.risk_band.toLowerCase().replace(/ /g, "-")}">
            ${foresight.risk_band}
          </span>
        </p>
        <p class="score-hero__note score-hero__note--wide">${foresightRiskMeaning(foresight)}</p>
      </div>
    </div>

    <p class="foresight-caveat">
      This is a warning sign, not a forecast. Nobody publishes population projections for individual
      Bengaluru wards, so growth here is an assumption: wards with more empty land and further from the
      centre are assumed to grow more, which is how the city actually grew from 2001 to 2011. Trust it
      for <em>which</em> wards are likely to come under pressure more than for exact population figures.
      Complaints data plays no part in it.
    </p>

    <h3 class="subsection-heading">If the city builds nothing more here</h3>
    <div class="category-grid">${projectionCards}</div>

    <h3 class="subsection-heading">What's flagged, and what it means</h3>
    ${foresightFlags(foresight)}
  `;
}

function render(wardFeature, accessibility, governance, livability, foresight) {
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
          <p class="score-hero__note">How easily people here can reach schools, hospitals, parks and public
            transport, allowing for how many others share them. 100 means as well served as the best-served
            wards in Bengaluru. ${Plain.standing(accessibility.wards_better_served, accessibility.wards_total, accessibility.wards_worse_served)}</p>
        </div>
      </div>
      ${governanceHero(governance)}
    </div>

    <h2 class="section-heading">Accessibility breakdown</h2>
    <div class="category-grid">${categoryCards}</div>

    ${governanceSection}

    ${foresightSection(foresight)}

    <div class="modules-note">
      <strong>Where should new facilities go?</strong> Use "Plan new facilities" on the
      <a href="map.html">map</a> to see where new schools, hospitals, parks or transport would help the
      worst-served residents most.
    </div>
  `;
  // Two keys, because the page now carries two ramps with opposite polarity:
  // the orange score ramp (higher = better) on everything above, and the
  // purple risk ramp (higher = worse) on the Foresight badge. One key saying
  // "higher = better served" would be actively misleading next to the other.
  legend.innerHTML =
    buildScoreLegendHTML("Score colour key") +
    (foresight ? buildRiskLegendHTML("Infrastructure risk") : "");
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

// Every ward has a Foresight row (the model needs only boundaries +
// accessibility, both of which cover all 198), so a 404 here is not expected
// the way it is for governance/livability — but it's still tolerated rather
// than failing the whole page, since the rest of the profile is unaffected.
async function fetchForesightOrNull(wardNo) {
  const res = await fetchWithTimeout(`${API_BASE}/api/foresight/${wardNo}`);
  if (res.status === 404) return null;
  if (!res.ok) throw new Error(`/api/foresight/${wardNo} returned ${res.status}`);
  return await res.json();
}

async function loadWard(wardNo) {
  try {
    const [wardFeature, accessibility, governance, livability, foresight] = await Promise.all([
      fetchJSON(`${API_BASE}/api/wards/${wardNo}`),
      fetchJSON(`${API_BASE}/api/accessibility/${wardNo}`),
      fetchGovernanceOrNull(wardNo),
      fetchLivabilityOrNull(wardNo),
      fetchForesightOrNull(wardNo),
    ]);
    render(wardFeature, accessibility, governance, livability, foresight);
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
