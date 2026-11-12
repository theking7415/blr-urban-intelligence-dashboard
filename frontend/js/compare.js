// Compare-two-wards page. Ward choice lives in the URL (?a=<no>&b=<no>) so a
// given comparison is linkable and survives a refresh.
//
// API_BASE (config.js), the two score ramps (colors.js) and the Foresight flag
// labels (foresight.js) come from scripts loaded before this one.
//
// NOTE ON POLARITY: every section on this page except Foresight is
// higher = better. Foresight's Infrastructure Risk runs the other way, so the
// rows carry a `ramp` and every place that decides a colour or picks a winner
// reads it — see comparisonRow. Getting this wrong would silently award the
// "lead" to whichever ward is in more trouble.

const selectA = document.getElementById("ward-a");
const selectB = document.getElementById("ward-b");
const swapButton = document.getElementById("swap-wards");
const content = document.getElementById("compare-content");
const legend = document.getElementById("score-legend");

let wards = [];

async function fetchWithTimeout(url, timeoutMs = 8000) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    return await fetch(url, { signal: controller.signal });
  } finally {
    clearTimeout(timer);
  }
}

async function fetchJSON(url, timeoutMs = 8000) {
  const res = await fetchWithTimeout(url, timeoutMs);
  if (!res.ok) throw new Error(`${url} returned ${res.status}`);
  return await res.json();
}

const delay = (ms) => new Promise((r) => setTimeout(r, ms));

// Retries a fetch-and-parse a few times before giving up — the backend can be
// slow/flaky under memory pressure (see CLAUDE.md), and a single stalled
// request out of several in flight shouldn't fail the whole page.
async function fetchJSONWithRetry(url, { attempts = 5, onRetry } = {}) {
  let lastErr;
  for (let i = 1; i <= attempts; i++) {
    try {
      return await fetchJSON(url);
    } catch (err) {
      lastErr = err;
      if (onRetry) onRetry(i, attempts);
      if (i < attempts) await delay(2000);
    }
  }
  throw lastErr;
}

// A 404 here is expected (a few wards have no matching grievance records —
// see CLAUDE.md) and resolves to null rather than retrying or failing the
// page; genuine network/server errors still retry like everything else. Used
// for both /api/governance and /api/livability, which share this shape.
async function fetchOrNull(url, { attempts = 5, onRetry } = {}) {
  let lastErr;
  for (let i = 1; i <= attempts; i++) {
    try {
      const res = await fetchWithTimeout(url);
      if (res.status === 404) return null;
      if (!res.ok) throw new Error(`${url} returned ${res.status}`);
      return await res.json();
    } catch (err) {
      lastErr = err;
      if (onRetry) onRetry(i, attempts);
      if (i < attempts) await delay(2000);
    }
  }
  throw lastErr;
}

function showMessage(html, isError = false, onRetryClick = null) {
  const retryButton = onRetryClick
    ? `<button type="button" class="compare-page__retry">Retry</button>`
    : "";
  content.innerHTML = `<p class="compare-page__message${isError ? " compare-page__message--error" : ""}">
    ${html}${retryButton}</p>`;
  legend.hidden = true;
  if (onRetryClick) {
    content.querySelector(".compare-page__retry").addEventListener("click", onRetryClick);
  }
}

// One badge circle + label, or a muted dash when the score doesn't exist for
// this ward (Governance/Livability aren't defined for all 198 — see CLAUDE.md).
// `headline` renders a larger badge for Livability — the number this card
// leads with — without disturbing the shared-column alignment the
// Accessibility/Governance pair relies on (see .ward-card__badges-sub below).
function badgeItem(label, score, { headline = false, ramp = "score" } = {}) {
  const badgeClass = `ward-card__badge${headline ? " ward-card__badge--headline" : ""}`;
  // The risk ramp's two lightest classes can't carry the stylesheet's white
  // badge text, so risk badges set their own foreground (see colors.js).
  const background = score != null
    ? (ramp === "risk" ? colorForRiskScore(score) : colorForAccessibilityScore(score))
    : null;
  const style = ramp === "risk"
    ? `background:${background}; color:${textColorForBackground(background)}`
    : `background:${background}`;
  const badge = score != null
    ? `<div class="${badgeClass}" style="${style}">${score.toFixed(0)}</div>`
    : `<div class="${badgeClass} ward-card__badge--muted">—</div>`;
  return `
    <div class="ward-card__badge-item${headline ? " ward-card__badge-item--headline" : ""}">
      ${badge}
      <span class="ward-card__badge-label">${label}</span>
    </div>
  `;
}

// Compact flag pills — names only. The full "what this means" explanation for
// each lives on the ward profile (linked below the card); repeating it twice
// over on a side-by-side page would bury the comparison itself.
function foresightFlagPills(foresight) {
  if (!foresight) return "";
  if (!foresight.flags.length) {
    return `<p class="ward-card__flags ward-card__flags--none">No Foresight flags</p>`;
  }
  const pills = foresight.flags
    .map((f) => `<span class="ward-card__flag">${FORESIGHT_FLAG_LABELS[f] || f}</span>`)
    .join("");
  return `<p class="ward-card__flags">${pills}</p>`;
}

function wardMetaCard(feature, scores, governance, livability, foresight, side) {
  const props = feature.properties;
  const population = Math.round(props.POP_TOTAL).toLocaleString("en-IN");
  return `
    <div class="ward-card ward-card--${side}">
      <div class="ward-card__badges">
        ${badgeItem("Livability", livability ? livability.livability_score : null, { headline: true })}
        <div class="ward-card__badges-sub">
          ${badgeItem("Accessibility", scores.accessibility_score)}
          ${badgeItem("Governance", governance ? governance.governance_score : null)}
          ${badgeItem("Risk", foresight ? foresight.infrastructure_risk : null, { ramp: "risk" })}
        </div>
      </div>
      <h2 class="ward-card__name">${props.WARD_NAME}</h2>
      <p class="ward-card__meta">Ward ${props.WARD_NO} · ${props.ASS_CONST1}</p>
      <dl class="ward-card__stats">
        <dt>Population</dt><dd>${population}</dd>
        <dt>Area</dt><dd>${props.AREA_SQ_KM} sq km</dd>
        <dt>Reservation</dt><dd>${props.RESERVATIO}</dd>
      </dl>
      ${foresightFlagPills(foresight)}
      <a class="ward-card__link" href="ward.html?ward=${props.WARD_NO}">Full profile →</a>
    </div>
  `;
}

// The headline score first, then one row per category, taking the labels and
// order from the API's own breakdown rather than restating them here (so this
// page can't drift out of sync with the ward deep-dive).
function rowsFor(scoresA, scoresB) {
  const rows = [{
    label: "Accessibility (overall)",
    a: scoresA.accessibility_score,
    b: scoresB.accessibility_score,
    headline: true,
  }];
  const bByCategory = Object.fromEntries(scoresB.categories.map((c) => [c.category, c]));
  for (const catA of scoresA.categories) {
    const catB = bByCategory[catA.category];
    if (!catB) continue;
    rows.push({ label: catA.label, a: catA.score, b: catB.score });
  }
  return rows;
}

// Single headline row — Livability has no sub-metrics of its own (it's just
// the Accessibility/Governance average), so there's nothing to break out.
function livabilityRowFor(livA, livB) {
  return [{ label: "Livability (overall)", a: livA.livability_score, b: livB.livability_score, headline: true }];
}

// Same shape as rowsFor, but for the three governance sub-metrics — which
// aren't array-shaped from the API (named fields, not a list), so built by
// hand rather than looped like the accessibility categories.
function governanceRowsFor(govA, govB) {
  return [
    { label: "Governance (overall)", a: govA.governance_score, b: govB.governance_score, headline: true },
    { label: "Complaint backlog", a: govA.backlog.score, b: govB.backlog.score },
    { label: "Complaint volume", a: govA.volume.score, b: govB.volume.score },
    { label: "Complaint trend", a: govA.trend.score, b: govB.trend.score },
  ];
}

// Foresight rows. `ramp: "risk"` flips both the colour ramp and the
// who's-winning logic in comparisonRow — on these three rows the LOWER number
// is the better-off ward.
function foresightRowsFor(foreA, foreB) {
  return [
    { label: "Infrastructure risk", a: foreA.infrastructure_risk, b: foreB.infrastructure_risk, headline: true, ramp: "risk" },
    { label: "Expected growth", a: foreA.growth.growth_pressure, b: foreB.growth.growth_pressure, ramp: "risk" },
    { label: "Strain from growth", a: foreA.service.service_erosion_score, b: foreB.service.service_erosion_score, ramp: "risk" },
  ];
}

// One mirrored row: Ward A's bar grows leftward from the centre label, Ward B's
// grows rightward, so the gap between them is visible at a glance. Bars are
// coloured by the shared accessibility ramp (colour = score band, same as the
// map); which ward is which is carried by column position and the names above,
// never by colour alone.
function comparisonRow(row) {
  const { a, b } = row;
  const isRisk = row.ramp === "risk";
  const color = isRisk ? colorForRiskScore : colorForAccessibilityScore;
  const diff = a - b;
  const tie = Math.abs(diff) < 0.05;
  // Which ward is better off. On a risk row that's the SMALLER number — the
  // arrow and the highlighted score must point at the ward in less trouble,
  // not simply at the bigger figure.
  const aAhead = isRisk ? diff < 0 : diff > 0;
  const verdict = tie
    ? `<span class="cmp-row__diff cmp-row__diff--tie">tie</span>`
    : `<span class="cmp-row__diff cmp-row__diff--${aAhead ? "a" : "b"}">
        ${Math.abs(diff).toFixed(1)} ${aAhead ? "◀" : "▶"}</span>`;
  return `
    <div class="cmp-row${row.headline ? " cmp-row--headline" : ""}${isRisk ? " cmp-row--risk" : ""}">
      <div class="cmp-side cmp-side--a">
        <span class="cmp-score${tie || aAhead ? " cmp-score--lead" : ""}">${a.toFixed(0)}</span>
        <div class="cmp-track cmp-track--a">
          <div class="cmp-fill" style="width:${a}%; background:${color(a)}"></div>
        </div>
      </div>
      <div class="cmp-middle">
        <span class="cmp-label">${row.label}</span>
        ${verdict}
      </div>
      <div class="cmp-side cmp-side--b">
        <div class="cmp-track cmp-track--b">
          <div class="cmp-fill" style="width:${b}%; background:${color(b)}"></div>
        </div>
        <span class="cmp-score${tie || !aAhead ? " cmp-score--lead" : ""}">${b.toFixed(0)}</span>
      </div>
    </div>
  `;
}

function render(featureA, scoresA, govA, livA, foreA, featureB, scoresB, govB, livB, foreB) {
  const livabilityRows = (livA && livB) ? livabilityRowFor(livA, livB).map(comparisonRow).join("") : "";
  const accessibilityRows =
    `<div class="cmp-section-heading">Accessibility</div>` +
    rowsFor(scoresA, scoresB).map(comparisonRow).join("");
  const governanceSection = (govA && govB)
    ? `<div class="cmp-section-heading">Governance</div>
       ${governanceRowsFor(govA, govB).map(comparisonRow).join("")}`
    : `<p class="cmp-governance-note">Governance data isn't available for one or both of these wards
         (a few wards have no matching grievance records — see the ward profile for details).</p>`;
  // Foresight sits last and is visually separated, because it is the one
  // section where a longer bar is bad news.
  const foresightSection = (foreA && foreB)
    ? `<div class="cmp-section-heading cmp-section-heading--risk">
         Foresight <span class="cmp-section-heading__polarity">lower = better</span>
       </div>
       ${foresightRowsFor(foreA, foreB).map(comparisonRow).join("")}`
    : "";
  content.innerHTML = `
    <div class="ward-cards">
      ${wardMetaCard(featureA, scoresA, govA, livA, foreA, "a")}
      ${wardMetaCard(featureB, scoresB, govB, livB, foreB, "b")}
    </div>
    <div class="cmp-table">
      ${livabilityRows}
      ${accessibilityRows}
      ${governanceSection}
      ${foresightSection}
    </div>
    <p class="compare-page__note">
      All scores run from 0 to 100. For Livability, Accessibility and Governance, higher is better.
      <strong>Foresight runs the other way</strong>: higher means more at risk of falling behind as the
      ward grows, so on those rows the shorter bar is the better-off ward (shown in purple). Scores allow
      for how many people live in each ward. Each ward's full profile shows the real figures behind every
      score: distances, how many people share each facility, complaint counts, and what each warning means.
    </p>
  `;
  // Two keys: the page now mixes both ramps, and one key claiming
  // "higher = better served" would misdescribe the Foresight rows.
  legend.innerHTML =
    buildScoreLegendHTML("Score colour key") +
    ((foreA && foreB) ? buildRiskLegendHTML("Infrastructure risk") : "");
  legend.hidden = false;
}

async function loadComparison(aNo, bNo) {
  showMessage("Loading comparison…");
  const onRetry = (attempt, attempts) =>
    showMessage(`Loading comparison… (retry ${attempt}/${attempts})`);
  try {
    const [featureA, scoresA, govA, livA, foreA, featureB, scoresB, govB, livB, foreB] = await Promise.all([
      fetchJSONWithRetry(`${API_BASE}/api/wards/${aNo}`, { onRetry }),
      fetchJSONWithRetry(`${API_BASE}/api/accessibility/${aNo}`, { onRetry }),
      fetchOrNull(`${API_BASE}/api/governance/${aNo}`, { onRetry }),
      fetchOrNull(`${API_BASE}/api/livability/${aNo}`, { onRetry }),
      fetchOrNull(`${API_BASE}/api/foresight/${aNo}`, { onRetry }),
      fetchJSONWithRetry(`${API_BASE}/api/wards/${bNo}`, { onRetry }),
      fetchJSONWithRetry(`${API_BASE}/api/accessibility/${bNo}`, { onRetry }),
      fetchOrNull(`${API_BASE}/api/governance/${bNo}`, { onRetry }),
      fetchOrNull(`${API_BASE}/api/livability/${bNo}`, { onRetry }),
      fetchOrNull(`${API_BASE}/api/foresight/${bNo}`, { onRetry }),
    ]);
    render(featureA, scoresA, govA, livA, foreA, featureB, scoresB, govB, livB, foreB);
  } catch (err) {
    console.error("Failed to load comparison after retries:", err);
    const reason = err.name === "AbortError"
      ? "The backend didn't respond in time."
      : "Couldn't load these wards.";
    showMessage(
      `${reason} Make sure the backend is running (<code>uvicorn backend.app:app</code>).`,
      true,
      () => loadComparison(aNo, bNo)
    );
  }
}

// Reflect the current picks in the URL so the comparison can be linked/refreshed.
function syncUrl(aNo, bNo) {
  const params = new URLSearchParams({ a: aNo, b: bNo });
  history.replaceState(null, "", `${window.location.pathname}?${params}`);
}

function onPickChange() {
  const aNo = Number(selectA.value);
  const bNo = Number(selectB.value);
  if (!aNo || !bNo) return;
  syncUrl(aNo, bNo);
  loadComparison(aNo, bNo);
}

function populateSelects(defaultA, defaultB) {
  const options = wards
    .map((w) => `<option value="${w.ward_no}">${w.ward_name} (Ward ${w.ward_no})</option>`)
    .join("");
  selectA.innerHTML = options;
  selectB.innerHTML = options;
  selectA.value = defaultA;
  selectB.value = defaultB;
}

async function init() {
  const params = new URLSearchParams(window.location.search);
  showMessage("Loading ward list…");
  try {
    wards = await fetchJSONWithRetry(`${API_BASE}/api/wards/list`, {
      onRetry: (attempt, attempts) => showMessage(`Loading ward list… (retry ${attempt}/${attempts})`),
    });
  } catch (err) {
    console.error("Failed to load ward list after retries:", err);
    showMessage(
      "Couldn't reach the backend. Make sure it's running (<code>uvicorn backend.app:app</code>).",
      true,
      () => init()
    );
    return;
  }
  if (!wards.length) {
    showMessage("No wards available.", true);
    return;
  }

  // Fall back to the first two wards so the page is never an empty shell.
  const valid = new Set(wards.map((w) => w.ward_no));
  const parse = (raw, fallback) => {
    const n = parseInt(raw, 10);
    return valid.has(n) ? n : fallback;
  };
  const aNo = parse(params.get("a"), wards[0].ward_no);
  const bNo = parse(params.get("b"), wards[1] ? wards[1].ward_no : wards[0].ward_no);

  populateSelects(aNo, bNo);
  selectA.addEventListener("change", onPickChange);
  selectB.addEventListener("change", onPickChange);
  swapButton.addEventListener("click", () => {
    const tmp = selectA.value;
    selectA.value = selectB.value;
    selectB.value = tmp;
    onPickChange();
  });

  syncUrl(aNo, bNo);
  loadComparison(aNo, bNo);
}

init();
