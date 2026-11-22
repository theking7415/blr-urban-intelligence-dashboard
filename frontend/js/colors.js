// Shared sequential colour ramp for accessibility scores (0-100), used by both
// the map choropleth and the ward deep-dive page so a given score always
// reads as the same colour everywhere on the site.
//
// ColorBrewer "Oranges", 5-class — CVD-safe, light->dark = low->high score,
// harmonised with the site's burnt-orange accent. Equal-interval bins over
// the fixed 0-100 scale so classes are honest and comparable across metrics.
const ACCESSIBILITY_RAMP = ["#feedde", "#fdbe85", "#fd8d3c", "#e6550d", "#a63603"];
const ACCESSIBILITY_BINS = [20, 40, 60, 80]; // upper edges; >80 falls in the last bucket

function colorForAccessibilityScore(score) {
  for (let i = 0; i < ACCESSIBILITY_BINS.length; i++) {
    if (score < ACCESSIBILITY_BINS[i]) return ACCESSIBILITY_RAMP[i];
  }
  return ACCESSIBILITY_RAMP[ACCESSIBILITY_RAMP.length - 1];
}

// Builds the inner HTML for a score legend (title + one swatch row per bin +
// a footer note). Shared by every page that shows accessibility-coloured
// elements (map choropleth, ward deep-dive score bars, compare page bars) so
// the legend always matches colorForAccessibilityScore exactly and looks
// identical everywhere. Callers supply the outer .score-legend container
// (see base.css) — this only fills its contents.
function buildScoreLegendHTML(title, note = "score / 100 · higher = better served") {
  const edges = [0, ...ACCESSIBILITY_BINS, 100];
  let rows = "";
  for (let i = 0; i < ACCESSIBILITY_RAMP.length; i++) {
    rows += `<div class="score-legend__row">
      <span class="score-legend__swatch" style="background:${ACCESSIBILITY_RAMP[i]}"></span>
      <span>${edges[i]}–${edges[i + 1]}</span>
    </div>`;
  }
  return `<div class="score-legend__key"><div class="score-legend__title">${title}</div>${rows}<div class="score-legend__foot">${note}</div></div>`;
}

// --- Foresight / Infrastructure Risk ramp -----------------------------------
//
// Foresight is the ONLY score on the platform where higher is WORSE (see
// scripts/compute_foresight.py). Reusing the Oranges ramp would mean "dark =
// good" on the Accessibility layer and "dark = bad" on the Foresight layer, in
// the same map control, one click apart — so risk gets a visibly different
// hue instead. ColorBrewer "Purples", 5-class: CVD-safe, reads as a distinct
// kind of number rather than a variation on the accessibility scale, and
// stays analytical rather than alarmist about what is explicitly a scenario.
const RISK_RAMP = ["#f2f0f7", "#cbc9e2", "#9e9ac8", "#756bb1", "#54278f"];

// Deliberately NOT the equal-interval 20-point bins the other scores use.
// Risk is compressed into roughly 39-82 by construction — every ward's
// per-capita service level falls when its population grows, so nothing lands
// near 0 — and equal-interval bins would put ~80% of wards in two colours.
// These edges (and their labels) mirror RISK_BAND_EDGES / RISK_BAND_LABELS in
// scripts/compute_foresight.py, so a ward's colour always matches the band
// name the API returns for it.
const RISK_BINS = [40, 50, 60, 70]; // upper edges; >70 falls in the last bucket
const RISK_BAND_LABELS = ["Low", "Moderate", "Elevated", "High", "Very high"];

function colorForRiskScore(score) {
  for (let i = 0; i < RISK_BINS.length; i++) {
    if (score < RISK_BINS[i]) return RISK_RAMP[i];
  }
  return RISK_RAMP[RISK_RAMP.length - 1];
}

// Risk legend: band name + numeric range per row, because the bins are
// uneven, so the numbers alone wouldn't tell you where "High" starts.
function buildRiskLegendHTML(title, note = "risk / 100 · higher = more at risk") {
  const edges = [0, ...RISK_BINS, 100];
  let rows = "";
  for (let i = 0; i < RISK_RAMP.length; i++) {
    rows += `<div class="score-legend__row">
      <span class="score-legend__swatch" style="background:${RISK_RAMP[i]}"></span>
      <span>${RISK_BAND_LABELS[i]} <span class="score-legend__range">${edges[i]}–${edges[i + 1]}</span></span>
    </div>`;
  }
  return `<div class="score-legend__key"><div class="score-legend__title">${title}</div>${rows}<div class="score-legend__foot">${note}</div></div>`;
}

// Readable text colour for a filled swatch, by WCAG relative luminance.
//
// Needed because the risk ramp's two lightest classes (#f2f0f7, #cbc9e2) carry
// ~47 of 198 wards between them, and the white badge text used elsewhere on
// the site is illegible on them. Applied to the Foresight badges only for now;
// the orange accessibility badges predate this and still hardcode white (their
// two lightest classes have the same problem) — worth revisiting in the
// Phase 7 design pass rather than restyling every page's badges here.
function textColorForBackground(hex) {
  const channel = (c) => {
    const v = parseInt(hex.slice(c, c + 2), 16) / 255;
    return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4);
  };
  const luminance = 0.2126 * channel(1) + 0.7152 * channel(3) + 0.0722 * channel(5);
  return luminance > 0.45 ? "#2b2b28" : "#ffffff";
}
