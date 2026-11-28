// Shared frontend config. Loaded first on every page, before any other script,
// so page scripts and shared components (search, colours) all agree on one
// API_BASE rather than each declaring its own (which would collide at load).

// Where the backend lives. Opened from this computer (localhost / 127.0.0.1),
// the pages talk to the local uvicorn; anywhere else (GitHub Pages) they talk
// to the Render service. If Render gives the service a different URL than
// this (it adds a suffix when the name is taken), change DEPLOYED_API_BASE.
const DEPLOYED_API_BASE = "https://blr-urban-intelligence-api.onrender.com";
const IS_LOCAL = ["localhost", "127.0.0.1", ""].includes(location.hostname);
const API_BASE = IS_LOCAL ? "http://127.0.0.1:8000" : DEPLOYED_API_BASE;

// Render's free plan puts the backend to sleep after 15 idle minutes, and the
// first request after that waits up to about a minute while it boots. The
// pages' own fetch timeouts (8–25 s) would give up long before then, so every
// API call awaits this first: one /api/health request with a long timeout,
// shared by the whole page. It always resolves (never rejects), so a backend
// that is really down still reaches each page's normal error and Retry UI.
// After 3 s it shows a note saying why the page is slow.
let backendReadyPromise = null;
function backendReady() {
  if (backendReadyPromise) return backendReadyPromise;
  backendReadyPromise = (async () => {
    const controller = new AbortController();
    const giveUp = setTimeout(() => controller.abort(), 90000);
    const showNote = setTimeout(showWakeBanner, 3000);
    try {
      await fetch(`${API_BASE}/api/health`, { signal: controller.signal });
    } catch (err) {
      console.warn("Backend health check failed:", err);
    } finally {
      clearTimeout(giveUp);
      clearTimeout(showNote);
      hideWakeBanner();
    }
  })();
  return backendReadyPromise;
}

function showWakeBanner() {
  if (document.getElementById("wake-banner")) return;
  const el = document.createElement("div");
  el.id = "wake-banner";
  el.className = "wake-banner";
  el.setAttribute("role", "status");
  el.textContent =
    "Starting the server… It goes to sleep when nobody has used the site for a while, so this can take up to a minute.";
  document.body.appendChild(el);
}

function hideWakeBanner() {
  const el = document.getElementById("wake-banner");
  if (el) el.remove();
}

// Start waking it as soon as the page loads, before any page script asks.
backendReady();
