// Shared Foresight copy: the short pill label and the plain-language "what
// this means" explanation behind every risk flag.
//
// Lives in its own file (rather than inside ward.js) because the map's ward
// panel and the ward deep-dive both show flags, and the two must never
// disagree about what a flag means — the same reasoning that put the score
// ramp in colors.js.
//
// Every explanation quotes the ward's own numbers AND the citywide cutoff it
// was judged against, both of which come from the API payload
// (/api/foresight/{ward_no}, whose `citywide` block is published by
// scripts/compute_foresight.py). Nothing here hardcodes a threshold, so
// retuning the model in that script updates this copy automatically.
//
// Loaded after colors.js, before the page's own script.

const FORESIGHT_FLAG_LABELS = {
  rapid_growth: "Rapid growth",
  steep_erosion: "Steep service erosion",
  projected_shortfall: "Projected shortfall",
  slips_behind: "Slips behind the city",
  schools_shortfall: "Schools gap ahead",
  hospitals_shortfall: "Hospitals gap ahead",
  parks_shortfall: "Parks gap ahead",
  transport_shortfall: "Transport gap ahead",
};

// Singular noun for "<X> access", plural for "new <X> are what's needed" —
// "Hospitals access" and "new transport are" both read wrong otherwise.
const FORESIGHT_CATEGORY_NOUNS = {
  schools: { access: "School", plural: "schools" },
  hospitals: { access: "Hospital", plural: "hospitals" },
  parks: { access: "Park", plural: "parks" },
  transport: { access: "Transport", plural: "transport links" },
};

const _n = (v) => Math.round(v).toLocaleString("en-IN");
const _1 = (v) => v.toFixed(1);
// Whole numbers for the risk score specifically: the ward page prints it in
// prose right beside the badge showing the same number, and 81.55 renders as
// "82" on the badge but "81.5" at one decimal — two different figures for one
// score, side by side.
const _0 = (v) => v.toFixed(0);

// The headline explanation of the risk score itself — the whole chain from
// projected population to lost score points, in one paragraph, so the number
// is never presented on its own.
function foresightRiskMeaning(f) {
  const { growth, service, citywide } = f;
  const scenario = citywide.scenario;
  return `Under the ${scenario.horizon} scenario, ${f.ward_name}'s population goes from
    ${_n(growth.population)} to ${_n(growth.projected_population)}
    (${growth.projected_growth_pct >= 0 ? "+" : ""}${_0(growth.projected_growth_pct)}%), while its
    facilities stay exactly as they are today. Measured against today's yardstick, its Accessibility
    Score would fall from ${_1(service.accessibility_score)} to
    ${_1(service.projected_accessibility_score)} — a loss of ${_1(service.service_erosion)} points.
    The Infrastructure Risk score of ${_0(f.infrastructure_risk)} (${f.risk_band}) is a summary of
    that fall.`;
}

// Plain-language "what this means" per flag. Each one states the evidence
// first, then spells out the consequence — a flag should never be a label the
// reader has to decode.
function foresightFlagExplanation(f, flag) {
  const { growth, service, citywide } = f;

  if (flag === "rapid_growth") {
    const multiple = growth.projected_population / growth.population;
    return `${_n(growth.population_density)} residents per sq km across ${_1(growth.area_sq_km)} sq km,
      ${_1(growth.centre_distance_km)} km from the city centre — one of the emptier, further-out wards,
      which is where Bengaluru has put most of its growth since 2011. Growth pressure
      ${_1(growth.growth_pressure)}/100 puts it in the fastest-growing fifth of wards (cutoff
      ${_1(citywide.growth_pressure_p80)}).
      <em>What this means:</em> plan this ward for roughly ${_n(growth.projected_population)} residents
      — ${multiple.toFixed(1)}× the ${_n(growth.population)} the 2011 census recorded — not for the
      population its current scores are divided by.`;
  }

  if (flag === "steep_erosion") {
    return `Population growth alone takes ${_1(service.service_erosion)} points off this ward's
      Accessibility Score, from ${_1(service.accessibility_score)} down to
      ${_1(service.projected_accessibility_score)} — among the steepest fifth of falls in the city
      (cutoff ${_1(citywide.service_erosion_p80)} points).
      <em>What this means:</em> nothing here has to get worse for service levels to drop. The same
      schools, hospitals, parks and stops simply spread across far more people.`;
  }

  if (flag === "projected_shortfall") {
    return `Once the projected population arrives, this ward's Accessibility Score is
      ${_1(service.projected_accessibility_score)}/100 — inside the worst-served fifth of wards
      (cutoff ${_1(citywide.projected_accessibility_p20)}).
      <em>What this means:</em> on today's facilities it ends up among the thinnest-served parts of
      the city, whatever its current score suggests.`;
  }

  if (flag === "slips_behind") {
    return `Today this ward sits above the citywide median for accessibility
      (${_1(service.accessibility_score)} vs ${_1(citywide.current_accessibility_median)}). After
      growth it sits below the projected median (${_1(service.projected_accessibility_score)} vs
      ${_1(citywide.projected_accessibility_median)}).
      <em>What this means:</em> this is the case the Accessibility Score cannot show you on its own —
      a ward that looks adequately served on today's map and won't be.
      ${citywide.counts.slips_behind} of 198 wards cross over this way.`;
  }

  const categoryFlag = flag.match(/^(schools|hospitals|parks|transport)_shortfall$/);
  if (categoryFlag) {
    const key = categoryFlag[1];
    const cat = f.categories.find((c) => c.category === key);
    if (!cat) return `This ward is projected to fall into the worst-served fifth of wards for ${key}.`;
    const noun = FORESIGHT_CATEGORY_NOUNS[key];
    return `${noun.access} access falls from ${_1(cat.score)} to ${_1(cat.projected_score)} out of 100,
      landing in the worst-served fifth of wards for ${noun.plural} (cutoff
      ${_1(citywide.category_projected_p20[key])}).
      <em>What this means:</em> a specific, buildable gap — new ${noun.plural} are what this ward needs
      to keep pace with the people arriving.`;
  }

  return `Flagged as <code>${flag}</code>.`;
}

// Shown for the ~half of wards that trip nothing. An empty flag list is a
// real result, not a gap in the data, and says something narrower than "this
// ward is fine" — so say exactly what it does mean.
function foresightNoFlagsNote(f) {
  return `No Foresight flags. This ward's growth pressure (${_1(f.growth.growth_pressure)}/100) and its
    projected service level (${_1(f.service.projected_accessibility_score)}/100) both sit inside the
    citywide norm, so it isn't among the wards most likely to fall behind. That is not the same as
    being well served today — the Accessibility Score above is what answers that.`;
}
