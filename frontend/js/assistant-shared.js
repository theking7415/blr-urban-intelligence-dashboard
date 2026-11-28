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

  // Mirrors backend/assistant.py's _FACILITY_LABELS / recommender.py's
  // FACILITY_TYPES. Duplicated here rather than shared with recommend.js
  // because that script only loads on map.html, while the assistant (full
  // page + bubble) loads on every page.
  const RECOMMENDATION_FACILITIES = [
    { key: "schools", label: "Government schools", icon: "🏫" },
    { key: "hospitals", label: "Public health centres", icon: "➕" },
    { key: "parks", label: "Parks", icon: "🌳" },
    { key: "bus_stops", label: "Bus stops", icon: "🚌" },
    { key: "metro_stations", label: "Metro stations", icon: "🚇" },
  ];

  function recommendationFacility(key) {
    return RECOMMENDATION_FACILITIES.find((f) => f.key === key);
  }

  // Icon-per-unit is the point (see CLAUDE.md — "3x hospitals" should read
  // as three plus-signs), but a budget of e.g. 40 would flood a 340px chat
  // bubble, so it collapses to a "icon x N" count past 10.
  function iconRow(icon, n) {
    if (n <= 10) return icon.repeat(n);
    return `${icon} <span class="assistant-rec__icon-count">× ${n}</span>`;
  }

  // Renders one facility type's placements as an icon row + a table of the
  // wards it picked — no map, per Aarav's call (a chat bubble has no map to
  // render into anyway, and a table is enough to answer "which wards").
  function renderRecommendationGroup(result) {
    const facility = recommendationFacility(result.facility_type);
    if (!facility) return "";
    // Columns a resident can read at a glance; the full sentence per site
    // (same wording as the map planner, js/plain-language.js) is under
    // "Why these sites". The impact report is shown once per answer, below
    // all facility types (renderRecommendation).
    const std = result.standard;
    const rows = result.placements
      .map((p) => `
          <tr>
            <td>${p.rank}</td>
            <td>${escapeHTML(p.ward_name || `Ward ${p.ward_no}`)}</td>
            <td>${Plain.people(p.people_newly_within).replace("about ", "~")}</td>
            <td>${Plain.distance(p.distance_before_m)}</td>
          </tr>
        `)
      .join("");

    const notes = Plain.recommendationSummary(result);
    const note = notes.map((n) => `<p class="assistant-rec__note">${n}</p>`).join("");
    const why = result.placements
      .map((p) => `<p><strong>${p.rank}.</strong> ${Plain.placementText(result.facility_type, p, result)}</p>`)
      .join("");
    const details = result.placements.length
      ? `<details class="method-note"><summary>Why ${result.placements.length === 1 ? "this site" : "these sites"}</summary>${why}</details>`
      : "";

    const noun = Plain.FACILITY_NOUNS[result.facility_type];
    const table = result.placements.length
      ? `
        <div class="assistant-rec__table-wrap">
          <table class="assistant-rec__table">
            <thead><tr><th>#</th><th>Ward</th><th>People newly within ${Plain.distance(std.radius_m)}</th><th>Nearest ${noun.one} now</th></tr></thead>
            <tbody>${rows}</tbody>
          </table>
        </div>
      `
      : "";

    return `
      <div class="assistant-rec__group">
        <div class="assistant-rec__group-heading">
          <span class="assistant-rec__icons">${iconRow(facility.icon, result.requested)}</span>
          ${facility.label}
        </div>
        ${table}
        ${note}
        ${details}
      </div>
    `;
  }

  function renderRecommendation(recommendation) {
    if (!recommendation || !recommendation.results) return "";
    const groups = recommendation.results.map(renderRecommendationGroup).join("");
    const report = recommendation.results.length
      ? `<details class="method-note"><summary>Impact report: what this plan achieves, and what it would take</summary>
           ${Plain.impactReport(recommendation.results)}</details>`
      : "";
    return `<div class="assistant-rec">${groups}${report}</div>`;
  }

  // The inline quick-form shown when a recommendation-shaped question named
  // no explicit budget. Submitting it doesn't call /api/recommend directly —
  // it re-asks the assistant with a synthetic question describing the
  // budget, so the same parse_recommendation_budget()/recommend() path in
  // backend/assistant.py runs either way and there's exactly one place that
  // turns a budget into placements.
  function renderBudgetForm(facilityTypes) {
    const highlight = new Set(facilityTypes || []);
    const fields = RECOMMENDATION_FACILITIES.map(
      (f) => `
        <label class="assistant-budget-form__field${highlight.has(f.key) ? " assistant-budget-form__field--highlight" : ""}">
          <span>${f.icon} ${f.label}</span>
          <input type="number" min="0" max="50" value="0" inputmode="numeric" class="assistant-budget-form__input" data-facility="${f.key}">
        </label>
      `
    ).join("");
    return `
      <div class="assistant-budget-form">
        ${fields}
        <label class="assistant-budget-form__growth">
          <input type="checkbox" class="assistant-budget-form__growth-input">
          <span>Weight toward wards expected to grow</span>
        </label>
        <button type="button" class="assistant-budget-form__submit">Get recommendations</button>
      </div>
    `;
  }

  // The growth phrase is matched by recommendation_population_basis() in
  // backend/assistant.py - keep the two in step.
  function describeBudgetAsQuestion(budget, growth) {
    const parts = Object.entries(budget).map(
      ([key, n]) => {
        const label = recommendationFacility(key).label.toLowerCase();
        return `${n} ${n === 1 ? label.replace(/s$/, "") : label}`;
      }
    );
    const basis = growth ? ", weighted toward wards expected to grow" : "";
    return `Recommend placements for ${parts.join(", ")}${basis}.`;
  }

  // Delegated so one listener per log covers every budget form ever rendered
  // into it (history replay, a fresh answer, a retry) without re-binding.
  function ensureBudgetFormDelegation(log) {
    if (log.dataset.budgetDelegated) return;
    log.dataset.budgetDelegated = "1";
    log.addEventListener("click", (e) => {
      const btn = e.target.closest(".assistant-budget-form__submit");
      if (!btn) return;
      const form = btn.closest(".assistant-budget-form");
      const budget = {};
      form.querySelectorAll(".assistant-budget-form__input").forEach((input) => {
        const n = parseInt(input.value, 10) || 0;
        if (n > 0) budget[input.dataset.facility] = n;
      });
      if (Object.keys(budget).length === 0) return;
      const growth = form.querySelector(".assistant-budget-form__growth-input")?.checked;
      form.remove();
      ask(log, describeBudgetAsQuestion(budget, growth));
    });
  }

  // Extra HTML appended after the Markdown answer text, for the two
  // recommendation-flow response shapes (see backend/assistant.py ask()).
  // Also reports whether the message needs the "wide" bubble treatment,
  // since a results table doesn't fit the normal 80%-width chat bubble.
  function renderExtras(data) {
    if (data.recommendation) return { html: renderRecommendation(data.recommendation), wide: true };
    if (data.needs_budget) return { html: renderBudgetForm(data.facility_types), wide: true };
    return { html: "", wide: false };
  }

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
      entry.recommendation = data.recommendation || null;
      entry.needsBudget = !!data.needs_budget;
      entry.facilityTypes = data.facility_types || [];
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
    await backendReady(); // see config.js: waits out a sleeping server first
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
    const extras = renderExtras(data);
    if (extras.wide) el.classList.add("assistant-msg--wide");
    el.innerHTML = `<div class="assistant-msg__bubble">${renderMarkdown(data.answer)}${extras.html}</div>`;
    ensureBudgetFormDelegation(log);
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
        const extras = renderExtras({
          recommendation: entry.recommendation,
          needs_budget: entry.needsBudget,
          facility_types: entry.facilityTypes,
        });
        if (extras.wide) answerEl.classList.add("assistant-msg--wide");
        answerEl.innerHTML = `<div class="assistant-msg__bubble">${renderMarkdown(entry.answer)}${extras.html}</div>`;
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
    ensureBudgetFormDelegation(log);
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
