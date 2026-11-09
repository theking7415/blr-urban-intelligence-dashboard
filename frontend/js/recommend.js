// Recommendation Engine UI (map.html only) — a budget selector control
// (top-right) that posts to /api/recommend and renders the results as
// coloured markers on the map plus a ranked, rationale-carrying list in the
// same control. Depends on `map` (the Leaflet instance from map.js, loaded
// first — see CLAUDE.md's script-load-order note: separate classic <script>
// tags share one top-level lexical scope, so map.js's top-level `const map`
// is visible here) and `API_BASE` (js/config.js).

const RECOMMEND_FACILITY_TYPES = [
  { key: "schools", label: "Schools", color: "#2563eb" },
  { key: "hospitals", label: "Hospitals", color: "#dc2626" },
  { key: "parks", label: "Parks", color: "#16a34a" },
  { key: "bus_stops", label: "Bus stops", color: "#d97706" },
  { key: "metro_stations", label: "Metro stations", color: "#7c3aed" },
];

let recommendMarkers = L.layerGroup();

function recommendFacility(key) {
  return RECOMMEND_FACILITY_TYPES.find((f) => f.key === key);
}

function formatMetres(m) {
  if (m == null) return "n/a";
  return m >= 1000 ? `${(m / 1000).toFixed(2)} km` : `${Math.round(m)} m`;
}

function placementRationale(facilityType, placement) {
  const scoreKey = `${facilityType}_score`;
  const score = placement[scoreKey];
  return (
    `Ward ${placement.ward_no}, population ${placement.population.toLocaleString("en-IN")}, ` +
    `currently scores ${score != null ? score.toFixed(1) : "n/a"}/100 on this category. ` +
    `Nearest existing facility today: ${formatMetres(placement.distance_before_m)} away. ` +
    `Placing one here cuts the citywide population-weighted average distance to the nearest ` +
    `${recommendFacility(facilityType).label.toLowerCase()} from ${formatMetres(placement.citywide_avg_before_m)} ` +
    `to ${formatMetres(placement.citywide_avg_after_m)}.`
  );
}

function renderRecommendResults(data) {
  recommendMarkers.clearLayers();
  const resultsEl = document.getElementById("recommend-results");
  const nonEmpty = data.results.filter((r) => r.placements.length > 0);

  if (nonEmpty.length === 0) {
    resultsEl.innerHTML = `<p class="recommend-status">No placements to recommend for that budget — try requesting at least one facility.</p>`;
    return;
  }

  resultsEl.innerHTML = nonEmpty
    .map((result) => {
      const facility = recommendFacility(result.facility_type);
      const rows = result.placements
        .map(
          (p) => `
            <li class="recommend-results__placement" data-ward="${p.ward_no}">
              <div class="recommend-results__placement-name">#${p.rank} ${p.ward_name}</div>
              <div class="recommend-results__placement-detail">${placementRationale(result.facility_type, p)}</div>
            </li>
          `
        )
        .join("");
      const shortfall =
        result.placed < result.requested
          ? `<p class="recommend-results__placement-detail">Only ${result.placed} of ${result.requested} requested — that's every currently-underserved ward for this category.</p>`
          : "";
      return `
        <div class="recommend-results__group">
          <div class="recommend-results__group-heading">
            <span class="recommend-results__swatch" style="background:${facility.color}"></span>
            ${facility.label}
          </div>
          <ul style="list-style:none;margin:0;padding:0;">${rows}</ul>
          ${shortfall}
        </div>
      `;
    })
    .join("");

  for (const result of nonEmpty) {
    const facility = recommendFacility(result.facility_type);
    result.placements.forEach((p) => {
      // Ward centroid isn't sent by the API (only distances/metres derived
      // from it) — look the ward up in scoresByWard's sibling, the loaded
      // GeoJSON, via the ward layer already on the map, so we don't need a
      // second lookup source of truth for coordinates.
      const wardLayerMatch = findWardLayer(p.ward_no);
      if (!wardLayerMatch) return;
      const center = wardLayerMatch.getBounds().getCenter();
      const marker = L.circleMarker(center, {
        radius: 7,
        color: "#fff",
        weight: 2,
        fillColor: facility.color,
        fillOpacity: 0.9,
      }).bindPopup(
        `<div class="recommend-marker-popup"><strong>${facility.label} #${p.rank}</strong><br>${p.ward_name}<br>${placementRationale(result.facility_type, p)}</div>`
      );
      recommendMarkers.addLayer(marker);
    });
  }
  recommendMarkers.addTo(map);
}

// wardLayer is map.js's L.geoJSON layer group of every ward polygon; walk its
// sub-layers to find the one for a given ward_no. Cheap enough at 198 wards
// and avoids map.js having to expose a lookup index it doesn't otherwise need.
function findWardLayer(wardNo) {
  let found = null;
  if (!wardLayer) return null;
  wardLayer.eachLayer((layer) => {
    if (layer.feature && layer.feature.properties.WARD_NO === wardNo) found = layer;
  });
  return found;
}

const recommendControl = L.control({ position: "topright" });
recommendControl.onAdd = function () {
  const div = L.DomUtil.create("div", "recommend-control");
  div.innerHTML = `
    <button type="button" class="recommend-toggle" id="recommend-toggle">
      <span>🏗 Plan new facilities</span>
      <span class="recommend-toggle__chevron" aria-hidden="true">▾</span>
    </button>
    <div class="recommend-body">
      <p class="recommend-status" id="recommend-initial-status">Set a budget per facility type, then get placements ranked by citywide impact.</p>
      ${RECOMMEND_FACILITY_TYPES.map(
        (f) => `
          <div class="recommend-field">
            <label for="recommend-input-${f.key}">${f.label}</label>
            <input type="number" id="recommend-input-${f.key}" min="0" max="50" value="0" inputmode="numeric">
          </div>
        `
      ).join("")}
      <button type="button" class="recommend-submit" id="recommend-submit">Get recommendations</button>
      <button type="button" class="recommend-clear" id="recommend-clear" hidden>Clear recommendations</button>
      <div id="recommend-results" class="recommend-results" hidden></div>
    </div>
  `;
  L.DomEvent.disableClickPropagation(div);
  L.DomEvent.disableScrollPropagation(div);
  return div;
};
recommendControl.addTo(map);

document.getElementById("recommend-toggle").addEventListener("click", (e) => {
  e.currentTarget.closest(".recommend-control").classList.toggle("recommend-control--open");
});

document.getElementById("recommend-submit").addEventListener("click", async () => {
  const budget = {};
  for (const f of RECOMMEND_FACILITY_TYPES) {
    const n = parseInt(document.getElementById(`recommend-input-${f.key}`).value, 10) || 0;
    if (n > 0) budget[f.key] = n;
  }

  const existingStatus = document.getElementById("recommend-initial-status");
  const submitBtn = document.getElementById("recommend-submit");
  const resultsEl = document.getElementById("recommend-results");
  const clearBtn = document.getElementById("recommend-clear");

  if (Object.keys(budget).length === 0) {
    if (existingStatus) {
      existingStatus.textContent = "Enter at least one facility count above zero.";
      existingStatus.classList.add("recommend-status--error");
    }
    return;
  }

  if (!wardLayer) {
    if (existingStatus) {
      existingStatus.textContent = "Still loading ward data — try again in a moment.";
      existingStatus.classList.add("recommend-status--error");
    }
    return;
  }

  submitBtn.disabled = true;
  submitBtn.textContent = "Calculating…";
  try {
    const res = await fetch(`${API_BASE}/api/recommend`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ budget }),
    });
    if (!res.ok) {
      const detail = await res.json().catch(() => ({}));
      throw new Error(detail.detail || `Request failed (${res.status})`);
    }
    const data = await res.json();
    resultsEl.hidden = false;
    clearBtn.hidden = false;
    if (existingStatus) existingStatus.remove();
    renderRecommendResults(data);
  } catch (err) {
    console.error("Recommendation request failed:", err);
    if (existingStatus) {
      existingStatus.textContent = `Couldn't get recommendations: ${err.message}`;
      existingStatus.classList.add("recommend-status--error");
    }
  } finally {
    submitBtn.disabled = false;
    submitBtn.textContent = "Get recommendations";
  }
});

document.getElementById("recommend-clear").addEventListener("click", () => {
  recommendMarkers.clearLayers();
  document.getElementById("recommend-results").hidden = true;
  document.getElementById("recommend-results").innerHTML = "";
  document.getElementById("recommend-clear").hidden = true;
  RECOMMEND_FACILITY_TYPES.forEach((f) => {
    document.getElementById(`recommend-input-${f.key}`).value = "0";
  });
});
