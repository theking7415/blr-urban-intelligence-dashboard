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
  return `<div class="score-legend__title">${title}</div>${rows}<div class="score-legend__foot">${note}</div>`;
}
