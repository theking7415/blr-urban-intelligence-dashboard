// Full-page chat interface for /api/assistant. The actual fetch/render/
// persistence logic lives in assistant-shared.js (shared with the floating
// bubble widget on every other page) — this file just wires that up to this
// page's DOM and restores any conversation already in progress.
//
// API_BASE (config.js) and AssistantShared (assistant-shared.js) come from
// scripts loaded before this one.

const log = document.getElementById("assistant-log");
const form = document.getElementById("assistant-form");
const input = document.getElementById("assistant-input");
const suggestions = document.getElementById("assistant-suggestions");

// If a conversation was started from the bubble on another page in this
// tab, it's already in sessionStorage — show it instead of starting blank.
const priorCount = AssistantShared.renderHistory(log);
if (priorCount > 0) suggestions.hidden = true;

form.addEventListener("submit", (e) => {
  e.preventDefault();
  const question = input.value.trim();
  if (!question) return;
  input.value = "";
  suggestions.hidden = true;
  AssistantShared.ask(log, question);
});

suggestions.querySelectorAll(".assistant-suggestion").forEach((btn) => {
  btn.addEventListener("click", () => {
    suggestions.hidden = true;
    AssistantShared.ask(log, btn.textContent);
  });
});
