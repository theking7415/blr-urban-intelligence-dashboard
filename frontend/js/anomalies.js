// Flagged anomalies page. Single endpoint (already sorted most-severe first
// by scripts/compute_anomalies.py), so — like departments.js — this is one
// fetch and one render, no picking/comparison state to manage.
//
// API_BASE (config.js) and colorForAccessibilityScore/buildScoreLegendHTML
// (colors.js) come from scripts loaded before this one.

const content = document.getElementById("anomalies-content");
const legend = document.getElementById("score-legend");

const FLAG_LABELS = {
  high_volume: "High complaint volume",
  poor_resolution: "Poor resolution rate",
  worsening_trend: "Worsening trend",
};

async function fetchWithTimeout(url, timeoutMs = 10000) {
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

// Plain-language sentence per flag, using the same raw numbers the CSV
// carries (nothing about the flag is hidden behind the z-score alone).
function flagDetail(ward, flag) {
  if (flag === "high_volume") {
    return `${ward.complaints_per_10k.toFixed(0)} complaints per 10,000 residents
      (z = ${ward.complaints_per_10k_zscore.toFixed(2)}) — well above the citywide norm.`;
  }
  if (flag === "poor_resolution") {
    return `${(ward.resolution_rate * 100).toFixed(1)}% resolution rate
      (z = ${ward.resolution_rate_zscore.toFixed(2)}) — well below the citywide norm.`;
  }
  return `Complaint volume changed ${ward.trend_delta_pct >= 0 ? "up" : "down"}
    ${Math.abs(ward.trend_delta_pct).toFixed(0)}% over the last 6 months
    (z = ${ward.trend_delta_pct_zscore.toFixed(2)}) — a sharper swing than almost every other ward.`;
}

function anomalyRow(ward) {
  const color = colorForAccessibilityScore(ward.governance_score);
  const flagPills = ward.flags
    .map((f) => `<span class="anomaly-flag anomaly-flag--${f}">${FLAG_LABELS[f] || f}</span>`)
    .join("");
  const flagDetails = ward.flags.map((f) => `<li>${flagDetail(ward, f)}</li>`).join("");

  return `
    <div class="anomaly-row">
      <div class="anomaly-row__badge" style="background:${color}">${ward.governance_score.toFixed(0)}</div>
      <div class="anomaly-row__main">
        <div class="anomaly-row__head">
          <a class="anomaly-row__ward" href="ward.html?ward=${ward.ward_no}">${ward.ward_name}</a>
          <span class="anomaly-row__wardno">Ward ${ward.ward_no}</span>
          <span class="anomaly-row__severity">severity ${ward.severity.toFixed(1)}</span>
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
  legend.innerHTML = buildScoreLegendHTML("Governance score colour key");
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
