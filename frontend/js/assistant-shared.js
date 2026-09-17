// Shared assistant chat logic — used by both the full /assistant page
// (assistant.js) and the floating bubble widget on every other page
// (assistant-widget.js), so a conversation started in one place shows up
// in the other. The backend itself is stateless per question (each question
// is resolved/grounded independently, see backend/assistant.py) — the
// *transcript* lives client-side in sessionStorage, scoped to one tab: it
// survives clicking between pages (map -> ward -> /assistant, etc.) but a
// hard reload starts the conversation over, same as most chat widgets (see
// the reload-detection block below for why sessionStorage alone isn't
// enough to get that — it survives a reload too, same as localStorage).
//
// API_BASE (config.js) must be loaded before this script.

const AssistantShared = (() => {
  const STORAGE_KEY = "assistant_transcript";
  const MAX_STORED = 50; // bounds storage growth; oldest exchanges drop off

  // sessionStorage persists across a reload just like localStorage does —
  // "new tab" is the only thing that naturally clears it. Getting "reload
  // clears it, navigating between pages doesn't" (Aarav's call, 2026-08-09)
  // needs an explicit check: the Navigation Timing API can tell a reload
  // apart from a normal navigation (a clicked link, typed URL, etc.).
  try {
    const navEntry = performance.getEntriesByType("navigation")[0];
    const isReload = navEntry ? navEntry.type === "reload" : false;
    if (isReload) sessionStorage.removeItem(STORAGE_KEY);
  } catch (err) {
    // Navigation Timing unavailable in this browser — leave history alone
    // rather than risk wiping it on a false positive.
  }

  function loadTranscript() {
    try {
      const raw = sessionStorage.getItem(STORAGE_KEY);
      return raw ? JSON.parse(raw) : [];
    } catch (err) {
      console.error("Couldn't read assistant transcript:", err);
      return [];
    }
  }

  function saveTranscript(transcript) {
    while (transcript.length > MAX_STORED) transcript.shift();
    sessionStorage.setItem(STORAGE_KEY, JSON.stringify(transcript));
  }

  // Written *before* the network call, not after. Navigating away (e.g.
  // clicking the widget's "open full page" link, or a topbar link) tears
  // down the page and cancels any in-flight fetch — if we only persisted on
  // success, that exchange would just vanish with no trace, which looked
  // like "the chat doesn't sync" but was really a lost request. Persisting
  // the question up front means an abandoned request still shows up
  // (as "didn't finish, retry") instead of disappearing silently.
  function persistPending(question) {
    const transcript = loadTranscript();
    const id = `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
    transcript.push({ id, question, status: "pending" });
    saveTranscript(transcript);
    return id;
  }

  function persistResolved(id, data) {
    const transcript = loadTranscript();
    const entry = transcript.find((e) => e.id === id);
    if (entry) {
      entry.status = "done";
      entry.answer = data.answer;
      entry.wards = data.wards || [];
    }
    saveTranscript(transcript);
  }

  function persistFailed(id) {
    const transcript = loadTranscript();
    const entry = transcript.find((e) => e.id === id);
    if (entry) entry.status = "error";
    saveTranscript(transcript);
  }

  async function fetchWithTimeout(url, options, timeoutMs) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), timeoutMs);
    try {
      return await fetch(url, { ...options, signal: controller.signal });
    } finally {
      clearTimeout(timer);
    }
  }

  // LLM calls run longer than the plain data endpoints elsewhere on the site
  // (those use 8-10s) and aren't cheap to retry automatically against a free
  // tier, so this waits longer and only retries on explicit user click.
  async function askBackend(question) {
    const res = await fetchWithTimeout(
      `${API_BASE}/api/assistant`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question }),
      },
      25000
    );
    if (!res.ok) {
      const body = await res.json().catch(() => ({}));
      throw new Error(body.detail || `${res.status}`);
    }
    return await res.json();
  }

  function escapeHTML(str) {
    const div = document.createElement("div");
    div.textContent = str;
    return div.innerHTML;
  }

  // Gemini answers come back as Markdown, so a raw dump showed literal "**"
  // and "*" in the chat bubbles. This renders the small subset the model
  // actually emits — bold, italic, inline code, bullet lists, headings —
  // and nothing else. escapeHTML() always runs FIRST, so the only tags in
  // the result are the ones added here; model output can never inject HTML.
  function inlineMarkdown(text) {
    return text
      .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
      .replace(/(^|[^*])\*(?!\s)([^*\n]+?)\*/g, "$1<em>$2</em>")
      .replace(/`([^`\n]+)`/g, "<code>$1</code>");
  }

  function renderMarkdown(raw) {
    const lines = escapeHTML(raw || "").split("\n");
    let html = "";
    let inList = null;
    let blankRun = false;

    for (const line of lines) {
      const bullet = line.match(/^\s*[*+-]\s+(.+)$/);
      const numbered = bullet ? null : line.match(/^\s*\d+[.)]\s+(.+)$/);
      const item = bullet || numbered;
      if (item) {
        const tag = bullet ? "ul" : "ol";
        if (inList && inList !== tag) {
          html += `</${inList}>`;
          inList = null;
        }
        if (!inList) {
          html += `<${tag} class="assistant-msg__list">`;
          inList = tag;
        }
        html += `<li>${inlineMarkdown(item[1])}</li>`;
        blankRun = false;
        continue;
      }

      if (inList) {
        html += `</${inList}>`;
        inList = null;
        blankRun = false;
      }

      if (!line.trim()) {
        blankRun = true;
        continue;
      }

      // A list already renders as its own block, so don't add a break after it.
      if (html && !/<\/[uo]l>$/.test(html)) html += blankRun ? "<br><br>" : "<br>";
      blankRun = false;

      const heading = line.match(/^\s*#{1,6}\s+(.+)$/);
      html += heading
        ? `<strong>${inlineMarkdown(heading[1])}</strong>`
        : inlineMarkdown(line);
    }

    if (inList) html += `</${inList}>`;
    return html;
  }

  function appendQuestion(log, question) {
    const el = document.createElement("div");
    el.className = "assistant-msg assistant-msg--question";
    el.innerHTML = `<div class="assistant-msg__bubble">${escapeHTML(question)}</div>`;
    log.appendChild(el);
    log.scrollTop = log.scrollHeight;
    return el;
  }

  function appendPending(log) {
    const el = document.createElement("div");
    el.className = "assistant-msg assistant-msg--answer assistant-msg--pending";
    el.innerHTML = `<div class="assistant-msg__bubble">Thinking…</div>`;
    log.appendChild(el);
    log.scrollTop = log.scrollHeight;
    return el;
  }

  function resolveAnswer(log, el, data) {
    el.classList.remove("assistant-msg--pending");
    el.innerHTML = `<div class="assistant-msg__bubble">${renderMarkdown(data.answer)}</div>`;
    log.scrollTop = log.scrollHeight;
  }

  function attachRetry(el, log, question) {
    el.querySelector(".assistant-msg__retry").addEventListener("click", () => ask(log, question));
  }

  function resolveError(log, el, question, err) {
    el.classList.remove("assistant-msg--pending");
    el.classList.add("assistant-msg--error");
    const reason = err.name === "AbortError"
      ? "The assistant didn't respond in time."
      : `Couldn't get an answer (${err.message}).`;
    el.innerHTML = `
      <div class="assistant-msg__bubble">
        ${reason} Make sure the backend is running with a valid <code>GEMINI_API_KEY</code>.
        <button type="button" class="assistant-msg__retry">Retry</button>
      </div>
    `;
    attachRetry(el, log, question);
    log.scrollTop = log.scrollHeight;
  }

  // Renders every past exchange already in the transcript — used when a
  // page/widget first mounts, so a question asked from the map's bubble is
  // there when you land on the full /assistant page (and vice versa). Any
  // entry still marked "pending" here was abandoned by a navigation before
  // its answer came back (see persistPending) — shown as a retry prompt,
  // not a spinner that will never resolve.
  function renderHistory(log) {
    log.innerHTML = "";
    const transcript = loadTranscript();
    for (const entry of transcript) {
      appendQuestion(log, entry.question);
      if (entry.status === "done") {
        const answerEl = document.createElement("div");
        answerEl.className = "assistant-msg assistant-msg--answer";
        answerEl.innerHTML = `<div class="assistant-msg__bubble">${renderMarkdown(entry.answer)}</div>`;
        log.appendChild(answerEl);
      } else {
        const el = document.createElement("div");
        el.className = "assistant-msg assistant-msg--answer assistant-msg--error";
        const reason = entry.status === "pending"
          ? "This didn't finish loading — you likely navigated away before the answer arrived."
          : "This question failed to get an answer.";
        el.innerHTML = `
          <div class="assistant-msg__bubble">${reason} <button type="button" class="assistant-msg__retry">Retry</button></div>
        `;
        attachRetry(el, log, entry.question);
        log.appendChild(el);
      }
    }
    log.scrollTop = log.scrollHeight;
    return transcript.length;
  }

  // Asks a question against `log` (any container using the .assistant-log /
  // .assistant-msg markup), persisting to the shared transcript immediately
  // (as pending) and again once resolved or failed.
  async function ask(log, question) {
    const id = persistPending(question);
    appendQuestion(log, question);
    const pending = appendPending(log);
    try {
      const data = await askBackend(question);
      persistResolved(id, data);
      resolveAnswer(log, pending, data);
    } catch (err) {
      persistFailed(id);
      console.error("Assistant request failed:", err);
      resolveError(log, pending, question, err);
    }
  }

  // True while `log` has a live in-flight request from this document (a
  // "Thinking…" bubble). Callers must not call renderHistory() while this
  // is true — e.g. reopening the bubble panel while its own question is
  // still loading — or a genuinely-loading answer gets overwritten with a
  // stale "didn't finish, retry" prompt while it's still on its way (that
  // prompt is only correct for a *previous* page's abandoned request, not
  // one this exact page is actively waiting on).
  function hasPendingRequest(log) {
    return !!log.querySelector(".assistant-msg--pending");
  }

  return { loadTranscript, renderHistory, ask, hasPendingRequest };
})();
