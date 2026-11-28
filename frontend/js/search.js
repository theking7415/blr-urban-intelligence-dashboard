// Ward search box for the shared topbar. Self-contained: it wires itself up if
// the page has a #ward-search element, and does nothing otherwise — so a page
// opts in purely by including the markup.
//
// Type to filter the 198 wards by name or number; Enter goes to the highlighted
// suggestion (or the single best match if you haven't arrowed down), clicking a
// suggestion does the same. Both land on that ward's deep-dive page.
(function () {
  const root = document.getElementById("ward-search");
  if (!root) return;

  const input = root.querySelector("#ward-search-input");
  const list = root.querySelector("#ward-search-results");
  const MAX_SUGGESTIONS = 8;

  let wards = [];        // [{ward_no, ward_name}]
  let matches = [];      // current filtered subset shown in the dropdown
  let activeIndex = -1;  // keyboard-highlighted row, -1 = none

  // The list is a few KB and never changes at runtime, so fetch it once.
  backendReady() // see config.js: waits out a sleeping server first
    .then(() => fetch(`${API_BASE}/api/wards/list`))
    .then((res) => res.json())
    .then((data) => { wards = data; })
    .catch((err) => {
      console.error("Ward search: couldn't load ward list:", err);
      input.placeholder = "Search unavailable (backend down)";
      input.disabled = true;
    });

  function matchesFor(query) {
    const q = query.trim().toLowerCase();
    if (!q) return [];
    const scored = [];
    for (const w of wards) {
      const name = (w.ward_name || "").toLowerCase();
      const numStr = String(w.ward_no);
      let rank;
      if (numStr === q) rank = 0;               // exact ward number
      else if (name.startsWith(q)) rank = 1;    // name starts with query
      else if (name.includes(q)) rank = 2;      // name contains query
      else if (numStr.startsWith(q)) rank = 3;  // ward number prefix
      else continue;
      scored.push({ ward: w, rank });
    }
    // Best matches first, then by ward number so ordering is stable.
    scored.sort((x, y) => x.rank - y.rank || x.ward.ward_no - y.ward.ward_no);
    return scored.slice(0, MAX_SUGGESTIONS).map((s) => s.ward);
  }

  function render() {
    if (!matches.length) {
      close();
      return;
    }
    list.innerHTML = matches
      .map(
        (w, i) =>
          `<li class="ward-search__item${i === activeIndex ? " ward-search__item--active" : ""}"
               role="option" id="ward-search-opt-${i}" data-index="${i}"
               aria-selected="${i === activeIndex}">
             <span class="ward-search__name">${w.ward_name}</span>
             <span class="ward-search__no">Ward ${w.ward_no}</span>
           </li>`
      )
      .join("");
    list.hidden = false;
    input.setAttribute("aria-expanded", "true");
    input.setAttribute(
      "aria-activedescendant",
      activeIndex >= 0 ? `ward-search-opt-${activeIndex}` : ""
    );
  }

  function close() {
    list.hidden = true;
    list.innerHTML = "";
    activeIndex = -1;
    input.setAttribute("aria-expanded", "false");
    input.setAttribute("aria-activedescendant", "");
  }

  function go(ward) {
    if (!ward) return;
    window.location.href = `ward.html?ward=${ward.ward_no}`;
  }

  input.addEventListener("input", () => {
    matches = matchesFor(input.value);
    activeIndex = -1;
    render();
  });

  input.addEventListener("keydown", (e) => {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      if (!matches.length) return;
      e.preventDefault();
      const step = e.key === "ArrowDown" ? 1 : -1;
      // Cycle through -1 (nothing highlighted), 0 … n-1, and back to -1. Shift
      // by 1 into 0…n so the modulo wraps cleanly, then shift back.
      const slots = matches.length + 1;
      activeIndex = ((activeIndex + 1 + step + slots) % slots) - 1;
      render();
    } else if (e.key === "Enter") {
      // Enter with nothing highlighted goes to the best match, so typing a
      // ward name and hitting Enter just works.
      go(activeIndex >= 0 ? matches[activeIndex] : matches[0]);
    } else if (e.key === "Escape") {
      close();
      input.blur();
    }
  });

  list.addEventListener("mousedown", (e) => {
    // mousedown (not click) so the input's blur doesn't close the list first.
    const item = e.target.closest(".ward-search__item");
    if (item) go(matches[Number(item.dataset.index)]);
  });

  input.addEventListener("blur", () => setTimeout(close, 120));
  input.addEventListener("focus", () => {
    if (input.value.trim()) {
      matches = matchesFor(input.value);
      render();
    }
  });
})();
