// Recommendation Engine UI (map.html only) — a budget selector control
// (top-right) that posts to /api/recommend and renders the results as
// coloured markers on the map plus a ranked, rationale-carrying list in the
// same control. Depends on `map` (the Leaflet instance from map.js, loaded
// first — see CLAUDE.md's script-load-order note: separate classic <script>
// tags share one top-level lexical scope, so map.js's top-level `const map`
// is visible here) and `API_BASE` (js/config.js).

const RECOMMEND_FACILITY_TYPES = [
  { key: "schools", label: "Government schools", color: "#2563eb" },
  { key: "hospitals", label: "Public health centres", color: "#dc2626" },
  { key: "parks", label: "Parks", color: "#16a34a" },
  { key: "bus_stops", label: "Bus stops", color: "#d97706" },
  { key: "metro_stations", label: "Metro stations", color: "#7c3aed" },
];

let recommendMarkers = L.layerGroup();

function recommendFacility(key) {
  return RECOMMEND_FACILITY_TYPES.find((f) => f.key === key);
}

// Wording lives in js/plain-language.js, shared with the assistant's
// recommendation tables so the two never describe a site differently.

function renderRecommendResults(data) {
  recommendMarkers.clearLayers();
  const resultsEl = document.getElementById("recommend-results");
  const nonEmpty = data.results.filter((r) => r.placements.length > 0);

  if (nonEmpty.length === 0) {
    const all = data.results.flatMap(Plain.recommendationSummary);
    resultsEl.innerHTML = `<p class="recommend-status">${all.length ? all.join(" ") : "No placements to recommend for that budget — try requesting at least one facility."}</p>`;
    return;
  }

  const basisNote = data.population_basis === "growth"
    ? `<p class="recommend-results__basis">Leaning toward wards expected to grow (Foresight's scenario).</p>`
    : "";
  resultsEl.innerHTML = basisNote + nonEmpty
    .map((result) => {
      const facility = recommendFacility(result.facility_type);
      const rows = result.placements
        .map(
          (p) => `
            <li class="recommend-results__placement" data-ward="${p.ward_no}">
              <div class="recommend-results__placement-name">#${p.rank} ${p.ward_name}</div>
              <div class="recommend-results__placement-detail">${Plain.placementText(result.facility_type, p, result)}</div>
            </li>
          `
        )
        .join("");
      const summary = Plain.recommendationSummary(result)
        .map((s) => `<p class="recommend-results__summary">${s}</p>`)
        .join("");
      return `
        <div class="recommend-results__group">
          <div class="recommend-results__group-heading">
            <span class="recommend-results__swatch" style="background:${facility.color}"></span>
            ${facility.label}
          </div>
          <ul style="list-style:none;margin:0;padding:0;">${rows}</ul>
          ${summary}
        </div>
      `;
    })
    .join("") + `
      <details class="method-note recommend-impact">
        <summary>Impact report: what this plan achieves, and what it would take</summary>
        ${Plain.impactReport(data.results)}
      </details>`;

  for (const result of nonEmpty) {
    const facility = recommendFacility(result.facility_type);
    result.placements.forEach((p) => {
      // The API returns the exact recommended site (a cell of the access
      // grid), not just a ward, so the marker goes where the facility would.
      const marker = L.circleMarker([p.lat, p.lon], {
        radius: 7,
        color: "#fff",
        weight: 2,
        fillColor: facility.color,
        fillOpacity: 0.9,
      }).bindPopup(
        `<div class="recommend-marker-popup"><strong>${facility.label} #${p.rank}: ${p.ward_name}</strong><br>${Plain.placementText(result.facility_type, p, result)}</div>`
      );
      recommendMarkers.addLayer(marker);
    });
  }
  recommendMarkers.addTo(map);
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
      <p class="recommend-status" id="recommend-initial-status">How many of each would you build? Each site goes where it brings the most people within walking distance of one for the first time, and the wards that need one most are listed first.</p>
      ${RECOMMEND_FACILITY_TYPES.map(
        (f) => `
          <div class="recommend-field">
            <label for="recommend-input-${f.key}">${f.label}</label>
            <input type="number" id="recommend-input-${f.key}" min="0" max="50" value="0" inputmode="numeric">
          </div>
        `
      ).join("")}
      <label class="recommend-growth">
        <input type="checkbox" id="recommend-growth">
        <span>Weight toward wards expected to grow</span>
      </label>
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

  const populationBasis = document.getElementById("recommend-growth").checked ? "growth" : "current";
  submitBtn.disabled = true;
  submitBtn.textContent = "Calculating…";
  try {
    await backendReady(); // see config.js
    const res = await fetch(`${API_BASE}/api/recommend`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ budget, population_basis: populationBasis }),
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
  document.getElementById("recommend-growth").checked = false;
});
