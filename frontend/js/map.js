const API_BASE = "http://127.0.0.1:8000";

const map = L.map("map", { zoomControl: true }).setView([12.9716, 77.5946], 11);

const wardStyle = {
  color: "#a9a69d",
  weight: 1,
  fillColor: "#e4e1da",
  fillOpacity: 0.85,
};

const wardHoverStyle = {
  color: "#c1521f",
  weight: 2,
  fillColor: "#f0c9ae",
  fillOpacity: 0.9,
};

const panel = document.getElementById("ward-panel");
const panelContent = document.getElementById("ward-panel-content");
document.getElementById("ward-panel-close").addEventListener("click", () => {
  panel.classList.add("ward-panel--hidden");
});

function showWardPanel(props) {
  const population = Math.round(props.POP_TOTAL).toLocaleString("en-IN");
  panelContent.innerHTML = `
    <h2>${props.WARD_NAME}</h2>
    <p class="ward-panel__meta">Ward ${props.WARD_NO} · ${props.ASS_CONST1} constituency</p>
    <dl>
      <dt>Population</dt><dd>${population}</dd>
      <dt>Area</dt><dd>${props.AREA_SQ_KM} sq km</dd>
      <dt>Reservation</dt><dd>${props.RESERVATIO}</dd>
    </dl>
  `;
  panel.classList.remove("ward-panel--hidden");
}

function onEachWard(feature, layer) {
  layer.on({
    mouseover: (e) => e.target.setStyle(wardHoverStyle),
    mouseout: (e) => e.target.setStyle(wardStyle),
    click: (e) => {
      showWardPanel(feature.properties);
      map.fitBounds(e.target.getBounds(), { maxZoom: 14 });
    },
  });
  layer.bindTooltip(feature.properties.WARD_NAME, { sticky: true });
}

fetch(`${API_BASE}/api/wards`)
  .then((res) => res.json())
  .then((geojson) => {
    L.geoJSON(geojson, { style: wardStyle, onEachFeature: onEachWard }).addTo(map);
  })
  .catch((err) => {
    console.error("Failed to load ward boundaries from API:", err);
    panelContent.innerHTML = `<p>Couldn't reach the backend at ${API_BASE}. Is it running?
      (<code>.venv/bin/uvicorn backend.app:app --reload</code>)</p>`;
    panel.classList.remove("ward-panel--hidden");
  });
