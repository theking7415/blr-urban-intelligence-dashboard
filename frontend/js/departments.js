// Department performance rankings page. Single endpoint, no ward picking, so
// this file is much simpler than compare.js/ward.js — one fetch, one render.
//
// API_BASE (config.js) and colorForAccessibilityScore/buildScoreLegendHTML
// (colors.js) come from scripts loaded before this one.

const content = document.getElementById("departments-content");
const legend = document.getElementById("score-legend");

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
    ? `<button type="button" class="departments-page__retry">Retry</button>`
    : "";
  content.innerHTML = `<p class="departments-page__message${isError ? " departments-page__message--error" : ""}">
    ${html}${retryButton}</p>`;
  legend.hidden = true;
  if (onRetryClick) {
    content.querySelector(".departments-page__retry").addEventListener("click", onRetryClick);
  }
}

// The API returns every complaint category with a `ranking_status`
// (scripts/compute_departments.py): "ranked", "not_department" (a catch-all or
// time-limited category) or "too_few" (not enough complaints to judge). Only
// "ranked" rows get a rank number; the other two are shown, with the reason,
// rather than dropped.

const BACKLOG_NORM = "all complaints filed at the same time";

function escapeText(s) {
  return String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
}

// "Street Light Not Working (293,579), Requirement For New Street Lights (7,086)…"
// — so a bare department name says what it actually handles.
function typesPhrase(types) {
  return types.map((t) => `${escapeText(t.type)} (${formatCount(t.count)})`).join(", ");
}

// Where the backlog is concentrated. Only worth saying when there IS a backlog
// (score below 50 = more still open than the norm); for a department that
// clears almost everything, "most stuck" would point at a handful of strays.
function stuckLine(dept) {
  if (dept.backlog.score >= 50 || !dept.stuck_complaint_types.length) return "";
  const items = dept.stuck_complaint_types
    .map((t) => `${escapeText(t.type)} — ${formatCount(t.count)} still open (${(t.open_share * 100).toFixed(0)}%)`)
    .join("; ");
  return `<li><span class="dept-row__label">Mostly stuck</span> ${items}.</li>`;
}

// One ranked row: rank, name, headline score + bar, what the department
// handles, and the evidence behind each scored component. Volume is shown for
// context but isn't part of the score (see compute_departments.py).
function departmentRow(dept, rank) {
  const color = colorForAccessibilityScore(dept.department_score);
  return `
    <div class="dept-row">
      <span class="dept-row__rank">${rank}</span>
      <div class="dept-row__main">
        <div class="dept-row__head">
          <span class="dept-row__name">${escapeText(dept.department)}</span>
          <span class="dept-row__score">${dept.department_score.toFixed(0)}</span>
        </div>
        <div class="dept-row__bar-track">
          <div class="dept-row__bar-fill" style="width:${dept.department_score}%; background:${color}"></div>
        </div>
        <ul class="dept-row__detail">
          <li><span class="dept-row__label">Handles</span> ${typesPhrase(dept.top_complaint_types)}.</li>
          <li><span class="dept-row__label">Unresolved ${dept.backlog.score.toFixed(0)}</span> ${backlogPhrase(dept.backlog, BACKLOG_NORM)}</li>
          ${stuckLine(dept)}
          <li><span class="dept-row__label">Complaint trend ${dept.trend.score.toFixed(0)}</span> ${trendPhrase(dept.trend)}</li>
          <li class="dept-row__context">${formatCount(dept.total_complaints)} complaints in total,
            ${dept.complaint_share_pct.toFixed(1)}% of all complaints citywide (for context; not part of the score).</li>
        </ul>
      </div>
    </div>
  `;
}

// Categories that aren't departments: no score, no rank — just what they are
// and what happened to the complaints in them.
function notDepartmentCard(dept) {
  const b = dept.backlog;
  const helpdesk = dept.helpdesk_logged_share >= 0.5
    ? ` ${(dept.helpdesk_logged_share * 100).toFixed(0)}% were logged by the WhatsApp help desk.`
    : "";
  return `
    <div class="dept-callout__item">
      <p class="dept-callout__name">${escapeText(dept.department)}
        <span class="dept-callout__count">${formatCount(dept.total_complaints)} complaints</span></p>
      <p class="dept-callout__text">${escapeText(dept.not_ranked_reason)}${helpdesk}
        <strong>${formatCount(b.open_complaints)} of ${formatCount(b.eligible_complaints)}</strong> complaints filed
        more than 3 months ago are still open (${(b.backlog_rate * 100).toFixed(0)}%).</p>
    </div>
  `;
}

function tooFewRow(dept) {
  const types = dept.top_complaint_types.length ? ` Handles: ${typesPhrase(dept.top_complaint_types)}.` : "";
  return `<li><strong>${escapeText(dept.department)}</strong> — ${escapeText(dept.not_ranked_reason)}${types}</li>`;
}

function render(departments) {
  const ranked = departments.filter((d) => d.ranking_status === "ranked");
  const notDept = departments.filter((d) => d.ranking_status === "not_department");
  const tooFew = departments.filter((d) => d.ranking_status === "too_few");

  const callout = notDept.length ? `
    <section class="dept-callout">
      <h2 class="dept-callout__heading">Not department-specific</h2>
      <p class="dept-callout__intro">These complaint categories aren't a BBMP department, so they aren't ranked.
        What happened to their complaints is still worth knowing.</p>
      ${notDept.map(notDepartmentCard).join("")}
    </section>` : "";

  const tooFewSection = tooFew.length ? `
    <section class="dept-too-few">
      <h2 class="dept-too-few__heading">Too few complaints to rank</h2>
      <ul class="dept-too-few__list">${tooFew.map(tooFewRow).join("")}</ul>
    </section>` : "";

  content.innerHTML = `
    ${callout}
    <div class="dept-list">${ranked.map((d, i) => departmentRow(d, i + 1)).join("")}</div>
    ${tooFewSection}
  `;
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
