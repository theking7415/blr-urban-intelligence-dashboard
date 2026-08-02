// Department performance rankings page. Single endpoint, no ward picking, so
// this file is much simpler than compare.js/ward.js — one fetch, one render.
//
// API_BASE (config.js) and colorForAccessibilityScore/buildScoreLegendHTML
// (colors.js) come from scripts loaded before this one.

const content = document.getElementById("departments-content");
const legend = document.getElementById("score-legend");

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
    ? `<button type="button" class="departments-page__retry">Retry</button>`
    : "";
  content.innerHTML = `<p class="departments-page__message${isError ? " departments-page__message--error" : ""}">
    ${html}${retryButton}</p>`;
  legend.hidden = true;
  if (onRetryClick) {
    content.querySelector(".departments-page__retry").addEventListener("click", onRetryClick);
  }
}

// One ranked row: rank number, name, headline score + bar, and the raw
// evidence behind it — same "show the evidence" principle as every other
// score card on the site (ward categories, governance metrics).
function departmentRow(dept, rank) {
  const color = colorForAccessibilityScore(dept.department_score);
  const pct = dept.trend_delta_pct;
  const direction = pct > 0.5 ? "up" : pct < -0.5 ? "down" : "flat";
  // Show the raw recent/prior counts alongside the percentage, not just the
  // percentage alone — a low-volume department can swing from a handful of
  // complaints to a few hundred and post a four/five-digit percentage change
  // that reads as absurd without the counts behind it (e.g. "up 92380%" from
  // 5 complaints to 4624). The score itself is already clipped to +/-50% (see
  // scripts/compute_departments.py); this is purely about the displayed text.
  const trendPhrase = direction === "flat"
    ? `${dept.recent_complaints} complaints in the last 6 months, about the same as the previous 6 (${dept.prior_complaints})`
    : `${dept.recent_complaints} complaints in the last 6 months vs ${dept.prior_complaints} in the previous 6 —
       ${direction} ${Math.abs(pct).toFixed(0)}% (${direction === "down" ? "improving" : "more strain"})`;

  return `
    <div class="dept-row">
      <span class="dept-row__rank">${rank}</span>
      <div class="dept-row__main">
        <div class="dept-row__head">
          <span class="dept-row__name">${dept.department}</span>
          <span class="dept-row__score">${dept.department_score.toFixed(0)}</span>
        </div>
        <div class="dept-row__bar-track">
          <div class="dept-row__bar-fill" style="width:${dept.department_score}%; background:${color}"></div>
        </div>
        <p class="dept-row__detail">
          ${dept.total_complaints.toLocaleString("en-IN")} complaints ·
          ${(dept.resolution_rate * 100).toFixed(1)}% resolved (resolution score ${dept.resolution_score.toFixed(0)}) ·
          ${dept.complaint_share_pct.toFixed(1)}% of citywide complaint volume (volume score ${dept.volume_score.toFixed(0)}) ·
          ${trendPhrase} (trend score ${dept.trend_score.toFixed(0)}).
        </p>
      </div>
    </div>
  `;
}

function render(departments) {
  const rows = departments.map((d, i) => departmentRow(d, i + 1)).join("");
  content.innerHTML = `<div class="dept-list">${rows}</div>`;
  legend.innerHTML = buildScoreLegendHTML("Score colour key");
  legend.hidden = false;
}

async function load() {
  showMessage("Loading department rankings…");
  try {
    const departments = await fetchJSON(`${API_BASE}/api/departments`);
    render(departments);
  } catch (err) {
    console.error("Failed to load department rankings:", err);
    const reason = err.name === "AbortError"
      ? "The backend didn't respond in time."
      : "Couldn't load department rankings.";
    showMessage(
      `${reason} Make sure the backend is running (<code>uvicorn backend.app:app</code>).`,
      true,
      () => load()
    );
  }
}

load();
