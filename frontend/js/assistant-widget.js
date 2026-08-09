// Floating chat bubble, mounted on every page except assistant.html itself
// (which already has the full-page version of this same UI). Self-mounting
// like search.js/theme.js — a page opts in just by including this script tag.
//
// Reuses AssistantShared for the actual fetch/render/persistence, so a
// question asked here shows up on the full /assistant page and vice versa
// (within the same tab — see assistant-shared.js for why it's per-tab).
// API_BASE (config.js) and AssistantShared (assistant-shared.js) come from
// scripts loaded before this one.

(() => {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "assistant-bubble";
  button.setAttribute("aria-label", "Open assistant chat");
  button.setAttribute("aria-expanded", "false");
  button.textContent = "💬";
  document.body.appendChild(button);

  const panel = document.createElement("div");
  panel.className = "assistant-bubble-panel";
  panel.hidden = true;
  panel.innerHTML = `
    <div class="assistant-bubble-panel__head">
      <span>Ask the assistant</span>
      <div class="assistant-bubble-panel__head-actions">
        <a href="assistant.html" class="assistant-bubble-panel__expand" title="Open full page">⤢</a>
        <button type="button" class="assistant-bubble-panel__close" aria-label="Close chat">×</button>
      </div>
    </div>
    <div class="assistant-log assistant-bubble-panel__log" aria-live="polite"></div>
    <form class="assistant-form assistant-bubble-panel__form">
      <input type="text" class="assistant-form__input" placeholder="Ask about any ward…"
        autocomplete="off" aria-label="Ask a question">
      <button type="submit" class="assistant-form__submit">Ask</button>
    </form>
  `;
  document.body.appendChild(panel);

  const log = panel.querySelector(".assistant-bubble-panel__log");
  const form = panel.querySelector(".assistant-bubble-panel__form");
  const input = form.querySelector(".assistant-form__input");
  const closeBtn = panel.querySelector(".assistant-bubble-panel__close");

  function open() {
    panel.hidden = false;
    button.setAttribute("aria-expanded", "true");
    if (!AssistantShared.hasPendingRequest(log)) {
      AssistantShared.renderHistory(log);
    }
    input.focus();
  }

  function close() {
    panel.hidden = true;
    button.setAttribute("aria-expanded", "false");
  }

  button.addEventListener("click", () => (panel.hidden ? open() : close()));
  closeBtn.addEventListener("click", close);

  form.addEventListener("submit", (e) => {
    e.preventDefault();
    const question = input.value.trim();
    if (!question) return;
    input.value = "";
    AssistantShared.ask(log, question);
  });
})();
