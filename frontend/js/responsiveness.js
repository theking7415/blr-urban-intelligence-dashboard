// Plain-language wording for the Responsiveness sub-metrics, shared by the ward,
// departments and anomalies pages so the same number is never described two
// different ways. Methodology: scripts/grievance_metrics.py.
//
// Same rule as js/plain-language.js: a plain lead a resident can follow, then
// the exact counts behind it so a planner can quote them.

function formatCount(n) {
  return Number(n).toLocaleString("en-IN");
}

// Complaint Backlog: complaints filed 90+ days ago that are still open,
// compared with how many would typically still be open for the same kinds of
// complaints filed at the same time. `b` = { open_complaints,
// eligible_complaints, backlog_rate, expected_rate, ratio }.
//
// `normLabel` says what "typical" was matched on: wards are compared with
// complaints of the same categories filed at the same time; departments only
// by filing date (the category IS the department, so matching on it would
// erase the very difference being measured).
function backlogPhrase(b, normLabel = "similar complaints filed at the same time elsewhere in the city") {
  const pct = (x) => {
    const v = x * 100;
    return v < 1 ? v.toFixed(1) : v.toFixed(0);
  };
  let lead;
  if (b.ratio >= 1.15) lead = `About ${b.ratio.toFixed(1)} times as many complaints are left unresolved here as is typical.`;
  else if (b.ratio <= 0.87) lead = `Fewer complaints are left unresolved here than is typical (${Math.round((1 - b.ratio) * 100)}% fewer).`;
  else lead = "About as many complaints are left unresolved here as is typical.";
  // The score shrinks small samples toward typical (BACKLOG_PRIOR in
  // scripts/grievance_metrics.py), so with few complaints the verdict can be
  // milder than the two raw percentages suggest. Say so, rather than let it
  // read as an arithmetic mistake.
  const rawRatio = b.expected_rate > 0 ? b.backlog_rate / b.expected_rate : b.ratio;
  const shrunk = rawRatio > 0 && Math.abs(Math.log(rawRatio / b.ratio)) > 0.2;
  const caveat = shrunk
    ? " With this few complaints some of the difference could be chance, so the score is toned down."
    : "";
  return `${lead} Of ${formatCount(b.eligible_complaints)} complaints filed more than 3 months ago,
    ${formatCount(b.open_complaints)} (${pct(b.backlog_rate)}%) are still open; for ${normLabel},
    about ${pct(b.expected_rate)}% would be.${caveat}`;
}

// Trend: complaints in the last 12 months vs the 12 before, judged against
// the city. Complaints rose ~70% citywide as more people started using BBMP's
// channels, so a raw rise alone would make almost everyone look worse.
// `t` = { recent_complaints, prior_complaints, trend_delta_pct,
// relative_trend_pct, city_change_pct }. relative_trend_pct is the *scored*
// figure, shrunk toward the city for small groups (TREND_PRIOR in
// scripts/grievance_metrics.py), and the phrase says so when that matters.
function trendPhrase(t) {
  if (!t.recent_complaints || !t.prior_complaints) {
    return `Too few complaints in the last two years to tell which way things are going
      (${formatCount(t.recent_complaints)} this year, ${formatCount(t.prior_complaints)} the year before),
      so this is scored as neutral.`;
  }
  const raw = t.trend_delta_pct;
  const rel = t.relative_trend_pct;
  const cityPct = t.city_change_pct;
  const rawRel = ((1 + raw / 100) / (1 + cityPct / 100) - 1) * 100;
  const moved = raw >= 0 ? `rose ${Math.abs(raw).toFixed(0)}%` : `fell ${Math.abs(raw).toFixed(0)}%`;
  let lead;
  if (Math.abs(rel) < 5) lead = "Complaints are changing at about the same pace as the rest of the city.";
  else if (rel > 0) lead = "Complaints are growing faster here than in the rest of the city, a warning sign.";
  else lead = raw < 0
    ? "Complaints are falling here while they rise across the city, a good sign."
    : "Complaints are growing more slowly here than in the rest of the city, a good sign.";
  const shrunk = Math.abs(rawRel - rel) >= 10;
  const caveat = shrunk ? " These counts are small, so the score allows for some of the change being chance." : "";
  return `${lead} They ${moved} over the past year (${formatCount(t.prior_complaints)} →
    ${formatCount(t.recent_complaints)}), against a citywide rise of ${cityPct.toFixed(0)}% that mostly reflects
    more people using BBMP's complaint channels.${caveat}`;
}
