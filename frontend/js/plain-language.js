// Shared plain-language helpers. Loaded on every page, before the page's own
// scripts and before assistant-shared.js.
//
// Writing rule for the whole site: every result leads with a sentence a
// resident can follow without a statistics background, then gives the
// figures behind it with plain labels, so a planner or activist can still
// quote exact numbers. No "median", "z", "per 10k" or "percentile" in the
// lead sentence. Technical method notes go in a collapsed "How this was
// worked out" block, never in the headline.

const Plain = (() => {
  // "1,24,039" -> "about 1,24,000". People counts come from the 2011 census,
  // placed within each ward on a 200 m grid by satellite-measured building
  // volume (GHSL), so the last few digits aren't real.
  function people(n) {
    if (n == null) return "an unknown number of";
    if (n < 1000) return Number(Math.round(n)).toLocaleString("en-IN");
    const digits = Math.floor(Math.log10(n)) + 1;
    const keep = Math.max(2, Math.min(3, digits - 2));
    const unit = 10 ** (digits - keep);
    return `about ${(Math.round(n / unit) * unit).toLocaleString("en-IN")}`;
  }

  const cap = (s) => s.charAt(0).toUpperCase() + s.slice(1);

  function count(n) {
    return Number(n).toLocaleString("en-IN");
  }

  function distance(m) {
    if (m == null) return "unknown";
    if (m >= 1000) return `${m % 1000 === 0 ? m / 1000 : (m / 1000).toFixed(1)} km`;
    return `${Math.round(m / 10) * 10} m`;
  }

  // 1 -> "1st", 22 -> "22nd"
  function ordinal(n) {
    const s = ["th", "st", "nd", "rd"];
    const v = n % 100;
    return n + (s[(v - 20) % 10] || s[v] || s[0]);
  }

  // Shares of people (not changes): whole numbers, "under 1" below 1%.
  function share(pct) {
    if (pct == null) return "";
    return pct < 1 ? "under 1" : String(Math.round(pct));
  }

  // Percentages rounded the way the copy states them, so a table and the
  // sentence beside it never disagree (84% vs "about 85%").
  function pctRounded(pct) {
    return pct < 10 ? pct.toFixed(0) : String(Math.round(pct / 5) * 5);
  }

  // A percentage change described the way people say it.
  function change(pct) {
    if (pct == null) return "";
    if (pct >= 100) {
      const x = 1 + pct / 100;
      if (x < 2.25) return "roughly double";
      if (x < 3.5) return x < 2.75 ? "become roughly two and a half times what it is now" : "roughly triple";
      return `become about ${Math.round(x)} times what it is now`;
    }
    return `rise by about ${pctRounded(pct)}%`;
  }

  // Where a ward stands among all wards, from how many score higher.
  // `better` = wards with a higher score, `total` = wards ranked.
  // `worse` = wards scoring strictly lower; when omitted, assume no ties.
  function standing(better, total, worse = total - better - 1) {
    const tied = total - better - worse - 1;
    if (worse === 0 && tied > 0) return `Tied for the worst with ${tied} other ward${tied === 1 ? "" : "s"}.`;
    if (better === 0 && tied > 0) return `Tied for the best with ${tied} other ward${tied === 1 ? "" : "s"}.`;
    if (better === 0) return `The best of all ${total} wards.`;
    if (worse === 0) return `The worst of all ${total} wards.`;
    if (better < total / 5) return `Among the best: only ${better} of ${total} wards ${better === 1 ? "does" : "do"} better.`;
    if (worse < total / 5) return `Among the worst: only ${worse} of ${total} wards ${worse === 1 ? "does" : "do"} worse.`;
    if (better < total * 0.4) return `Better than most: ahead of ${worse} of ${total} wards.`;
    if (worse < total * 0.4) return `Worse than most: behind ${better} of ${total} wards.`;
    return `Around the middle: ahead of ${worse} of ${total} wards.`;
  }

  // "1 per 1,500 residents" from a per-10,000 rate.
  function onePer(per10k) {
    const n = 10000 / per10k;
    const r = n >= 10000 ? Math.round(n / 1000) * 1000 : n >= 1000 ? Math.round(n / 100) * 100 : Math.round(n / 10) * 10;
    return `1 for every ${r.toLocaleString("en-IN")} residents`;
  }

  // One accessibility category's evidence, in everyday units. `a` is a
  // category (or transport mode) from /api/accessibility/{ward}; per_10k is
  // the scored figure: supply within reach, shared among everyone who can
  // reach it (2SFCA).
  // Singular / plural nouns per Accessibility category, for running text.
  const ACCESS_NOUNS = {
    schools: ["school", "schools"],
    public_hospitals: ["public hospital or health centre", "public hospitals and health centres"],
    private_hospitals: ["private hospital", "private hospitals"],
    parks: ["park", "parks"],
    bus_stops: ["bus stop", "bus stops"],
    metro_stations: ["metro station", "metro stations"],
  };

  function accessAmounts(cat, a) {
    const km = distance(a.catchment_m);
    const t = a.typical;
    const [one, many] = ACCESS_NOUNS[cat];
    const nearest = `Nearest ${one}
      for a typical resident: ${distance(a.nearest_m)} (typical ward: ${distance(t.nearest_m)}).`;
    let share;
    if (cat === "parks") {
      // hectares per 10,000 people = square metres per person
      share = `Public park space within ${km}, shared with everyone else nearby: about
        ${a.per_10k < 10 ? a.per_10k.toFixed(1) : Math.round(a.per_10k)} sq m per resident (typical ward:
        ${t.per_10k < 10 ? t.per_10k.toFixed(1) : Math.round(t.per_10k)} sq m).`;
    } else if (cat === "bus_stops") {
      share = `Buses stopping within ${km}: about ${Math.round(a.per_10k / 10)} departures a weekday for
        every 1,000 residents who share them (typical ward: ${Math.round(t.per_10k / 10)}).`;
    } else if (a.per_10k <= 0) {
      share = `No ${one} within ${km}.`;
    } else {
      share = `${cap(many)} within ${km}, shared with everyone else nearby: ${onePer(a.per_10k)}` +
        (t.per_10k > 0 ? ` (typical ward: ${onePer(t.per_10k).replace("1 for every ", "1 per ")}).` : ".");
    }
    return `${nearest} ${share}`;
  }

  // --- Recommendation Engine ------------------------------------------------
  // The engine (backend/recommender.py) places sites to bring the most people
  // within a walking-distance standard of a facility. Each result carries its
  // standard (`result.standard`) and the census head counts behind it.

  const FACILITY_NOUNS = {
    schools: { one: "school", many: "schools", label: "Government schools" },
    hospitals: { one: "health centre", many: "health centres", label: "Public health centres" },
    parks: { one: "park", many: "parks", label: "Parks" },
    bus_stops: { one: "bus stop", many: "bus stops", label: "Bus stops" },
    metro_stations: { one: "metro station", many: "metro stations", label: "Metro stations" },
  };

  // "within 1 km of a government primary school"
  function withinPhrase(std) {
    return `within ${distance(std.radius_m)} of a ${std.facility_one}`;
  }

  // Where this ward stands on the standard today, ties handled.
  function wardContext(p, std) {
    const pct = p.ward_share_outside_pct;
    const larger = p.wards_with_larger_share_outside;
    const same = p.wards_with_same_share_outside || 0;
    const head = pct >= 99.5
      ? `Nobody in ${p.ward_name} lives ${withinPhrase(std)} today`
      : pct < 0.5
        ? `Almost everyone in ${p.ward_name} already lives ${withinPhrase(std)}; the people this site reaches are mostly just across the ward boundary`
        : `In ${p.ward_name}, ${share(pct)}% of residents don't live ${withinPhrase(std)} today`;
    if (pct < 0.5) return `${head}.`;
    let rank;
    if (larger === 0 && same > 0) rank = `, tied for the worst in the city with ${same} other ward${same === 1 ? "" : "s"}`;
    else if (larger === 0) rank = ", the worst ward in the city";
    else if (larger < p.wards_total / 5) rank = `, among the worst in the city (only ${larger} ward${larger === 1 ? " is" : "s are"} worse off)`;
    else rank = "";
    return `${head}${rank}.`;
  }

  // One recommended site, explained.
  function placementText(facilityType, p, result) {
    const std = result.standard;
    let nearest = p.distance_before_m != null
      ? ` The nearest existing one is ${distance(p.distance_before_m)} away.`
      : "";
    if (facilityType === "bus_stops" && p.nearest_any_stop_m != null && p.nearest_any_stop_m < (p.distance_before_m ?? Infinity)) {
      const n = p.nearest_any_stop_departures;
      nearest = ` There is a stop ${distance(p.nearest_any_stop_m)} away, but only ${n} bus${n === 1 ? "" : "es"} stop
        there on a weekday; the nearest stop with regular service is ${distance(p.distance_before_m)} away.`;
    }
    return `This site would put ${people(p.people_newly_within)} people ${withinPhrase(std)} for the first time.
      ${wardContext(p, std)}${nearest}`;
  }

  // One line under a facility type's list of sites.
  function recommendationSummary(result) {
    const noun = FACILITY_NOUNS[result.facility_type];
    const n = result.placed;
    const parts = [];
    if (n > 1) {
      parts.push(`Together, these ${n} ${noun.many} would put ${people(result.people_newly_within)} people
        ${withinPhrase(result.standard)} for the first time.`);
    }
    if (result.stopped_early) {
      parts.push(n === 0
        ? `Everyone already lives ${withinPhrase(result.standard)}, so there's nowhere a new one would add to that.`
        : `Only ${n} of the ${result.requested} requested: after that, everyone lives ${withinPhrase(result.standard)}.`);
    }
    return parts;
  }

  // The impact report: one block for the whole plan (shown once in the
  // planner, not under every site). For each facility type: the standard and
  // where it comes from, who is outside it today, what this plan does, and
  // what reaching nearly everyone would take.
  function impactReport(results) {
    const rows = results.map((r) => {
      const noun = FACILITY_NOUNS[r.facility_type];
      const std = r.standard;
      const need = r.facilities_to_reach_most;
      const takes = need == null
        ? ""
        : ` Reaching ${r.most_share_pct}% of them would take about ${count(need)} new ${noun.many} placed this way,
            so this plan is ${share(r.budget_share_of_need_pct)}% of that.`;
      const growth = r.population_basis === "growth"
        ? " Sites lean toward wards expected to grow; people counts are still the 2011 Census." : "";
      const why = std.basis.charAt(0).toUpperCase() + std.basis.slice(1);
      return `<li><strong>${noun.label}.</strong> Standard: living ${withinPhrase(std)}.
        <span class="impact-report__basis">${why}.</span>
        Today ${people(r.people_outside_before)} people (${share(r.share_outside_before_pct)}% of the city) live
        further away than that. This plan brings ${people(r.people_newly_within)} of them within reach, leaving
        ${people(r.people_outside_after)}.${takes}${growth}</li>`;
    }).join("");
    return `<ul class="impact-report">${rows}</ul>
      <p>How sites are picked: one at a time, each where it would bring the most people within the standard who
        aren't already, so overlapping sites aren't double-counted. The list then puts the neediest ward first:
        the one where the largest share of residents lives outside the standard today. Each site's head count is
        what it adds on top of the sites picked before it, so a site near another one may show fewer people than
        it would on its own. Sites are never placed on defence land or
        airports, or where almost nobody lives. Government schools and public health centres come from the
        state's own KGIS registries; private schools and clinics aren't counted, because they don't serve everyone.
        Distances are straight-line. People are the 2011 Census, placed within each ward by building volume.</p>`;
  }

  return {
    people, count, distance, ordinal, change, cap, pctRounded, share, standing, onePer, accessAmounts,
    FACILITY_NOUNS, withinPhrase, placementText, recommendationSummary, impactReport,
  };
})();
