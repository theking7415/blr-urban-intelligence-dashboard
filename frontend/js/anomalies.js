// Flagged anomalies page. Single endpoint (already sorted most-severe first
// by scripts/compute_anomalies.py), so — like departments.js — this is one
// fetch and one render, no picking/comparison state to manage.
//
// API_BASE (config.js) and colorForAccessibilityScore/buildScoreLegendHTML
// (colors.js) come from scripts loaded before this one.

const content = document.getElementById("anomalies-content");
const legend = document.getElementById("score-legend");

const FLAG_LABELS = {
  high_volume: "Unusually many complaints",
  high_backlog: "Many complaints left unresolved",
  worsening_trend: "Complaints rising fast",
};

async function fetchWithTimeout(url, timeoutMs = 10000) {
  await backendReady(); // see config.js: waits out a sleeping server first
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    return await fetch(url, { signal: controller.signal });
  } finally {
    clearTimeout(timer);
  }
}

async function fetchJSON(url, timeoutMs = 10000) {
  const res = await fetchWithTimeout(url, timeoutMs);
  if (!res.ok) throw new Error(`${url} returned ${res.status}`);
  return await res.json();
}

function showMessage(html, isError = false, onRetryClick = null) {
  const retryButton = onRetryClick
    ? `<button type="button" class="anomalies-page__retry">Retry</button>`
    : "";
  content.innerHTML = `<p class="anomalies-page__message${isError ? " anomalies-page__message--error" : ""}">
    ${html}${retryButton}</p>`;
  legend.hidden = true;
  if (onRetryClick) {
    content.querySelector(".anomalies-page__retry").addEventListener("click", onRetryClick);
  }
}

// Plain-language sentence per flag with the real numbers behind it. The
// statistical distance from typical (a robust z-score) is kept, but labelled
// and tucked at the end for anyone checking the call.
function zNote(z) {
  return `<span class="anomaly-row__z">How unusual: ${Math.abs(z).toFixed(1)} on a scale where 2.5 or more
    gets flagged.</span>`;
}

function flagDetail(ward, flag) {
  if (flag === "high_volume") {
    const times = ward.complaints_per_10k / ward.typical_complaints_per_10k;
    return `About ${times.toFixed(1)} times as many complaints per person as the typical ward:
      ${(ward.complaints_per_10k / 10).toFixed(0)} for every 1,000 residents since 2020, against
      ${(ward.typical_complaints_per_10k / 10).toFixed(0)}. ${zNote(ward.complaints_per_10k_zscore)}`;
  }
  if (flag === "high_backlog") {
    return `${backlogPhrase({
      open_complaints: ward.backlog_open,
      eligible_complaints: ward.backlog_eligible,
      backlog_rate: ward.backlog_rate,
      expected_rate: ward.backlog_expected_rate,
      ratio: ward.backlog_ratio,
    })} ${zNote(ward.backlog_zscore)}`;
  }
  return `${trendPhrase(ward)} ${zNote(ward.trend_zscore)}`;
}

function anomalyRow(ward) {
  const color = colorForAccessibilityScore(ward.responsiveness_score);
  const flagPills = ward.flags
    .map((f) => `<span class="anomaly-flag anomaly-flag--${f}">${FLAG_LABELS[f] || f}</span>`)
    .join("");
  const flagDetails = ward.flags.map((f) => `<li>${flagDetail(ward, f)}</li>`).join("");

  return `
    <div class="anomaly-row">
      <div class="anomaly-row__badge" style="background:${color}">${ward.responsiveness_score.toFixed(0)}</div>
      <div class="anomaly-row__main">
        <div class="anomaly-row__head">
          <a class="anomaly-row__ward" href="ward.html?ward=${ward.ward_no}">${ward.ward_name}</a>
          <span class="anomaly-row__wardno">Ward ${ward.ward_no}</span>
          <span class="anomaly-row__severity">Responsiveness score ${ward.responsiveness_score.toFixed(0)}/100</span>
        </div>
        <div class="anomaly-row__flags">${flagPills}</div>
        <ul class="anomaly-row__detail">${flagDetails}</ul>
      </div>
    </div>
  `;
}

function render(anomalies) {
  if (!anomalies.length) {
    content.innerHTML = `<p class="anomalies-page__empty">No wards currently cross the anomaly threshold.</p>`;
    legend.hidden = true;
    return;
  }
  const rows = anomalies.map(anomalyRow).join("");
  content.innerHTML = `<div class="anomaly-list">${rows}</div>`;
  legend.innerHTML = buildScoreLegendHTML("Responsiveness score colour key");
  legend.hidden = false;
}

async function load() {
  showMessage("Loading flagged anomalies…");
  try {
    const anomalies = await fetchJSON(`${API_BASE}/api/anomalies`);
    render(anomalies);
  } catch (err) {
    console.error("Failed to load anomalies:", err);
    const reason = err.name === "AbortError"
      ? "The backend didn't respond in time."
      : "Couldn't load flagged anomalies.";
    showMessage(
      `${reason} Make sure the backend is running (<code>uvicorn backend.app:app</code>).`,
      true,
      () => load()
    );
  }
}

load();
