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
  rapid_growth: "Likely to grow fast",
  steep_erosion: "Services stretched by growth",
  projected_shortfall: "Likely to end up underserved",
  slips_behind: "Fine today, behind tomorrow",
  schools_shortfall: "Schools gap ahead",
  public_hospitals_shortfall: "Public hospitals gap ahead",
  private_hospitals_shortfall: "Private hospitals gap ahead",
  parks_shortfall: "Parks gap ahead",
  transport_shortfall: "Transport gap ahead",
};

// Singular noun for "<X> access", plural for "new <X> are what's needed" —
// "Hospitals access" and "new transport are" both read wrong otherwise.
const FORESIGHT_CATEGORY_NOUNS = {
  schools: { access: "School", plural: "schools" },
  public_hospitals: { access: "Public hospital", plural: "public hospitals and health centres" },
  private_hospitals: { access: "Private hospital", plural: "private hospitals" },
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

// The headline explanation of the risk score itself: the whole chain from
// population growth to lost score points, in one paragraph, so the number is
// never presented on its own.
function foresightRiskMeaning(f) {
  const { growth, service } = f;
  return `If ${f.ward_name} grows as assumed (from ${_n(growth.population)} residents in 2011 to around
    ${_n(growth.projected_population)} by 2035) and nothing new is built, the same schools, hospitals, parks
    and transport would be shared by many more people. Its Accessibility Score would fall from
    ${_0(service.accessibility_score)} to ${_0(service.projected_accessibility_score)}. The risk score of
    ${_0(f.infrastructure_risk)} (${f.risk_band.toLowerCase()}) sums this up: it is mostly how poorly served the
    ward would end up, and partly how far it would fall. Higher means more at risk.`;
}

// Plain-language "what this means" per flag: the evidence first, then the
// consequence, then the threshold it was judged against so a planner can
// check the call.
function foresightFlagExplanation(f, flag) {
  const { growth, service, citywide } = f;

  if (flag === "rapid_growth") {
    const multiple = growth.projected_population / growth.population;
    return `This ward still has room to build (${_n(growth.population_density)} people per sq km in 2011) and
      sits ${_1(growth.centre_distance_km)} km from the city centre. Wards like that are where Bengaluru has done
      most of its growing. It is in the fastest-growing fifth of wards.
      <em>What this means:</em> plan for roughly ${multiple.toFixed(1)} times the ${_n(growth.population)} people the
      2011 census counted, not for the 2011 figure its current scores are based on.
      <span class="foresight-flag__basis">(Expected-growth score ${_0(growth.growth_pressure)}/100; the top fifth starts
      at ${_0(citywide.growth_pressure_p80)}.)</span>`;
  }

  if (flag === "steep_erosion") {
    return `Population growth alone would take ${_0(service.service_erosion)} points off this ward's Accessibility
      Score (${_0(service.accessibility_score)} → ${_0(service.projected_accessibility_score)}), one of the
      biggest drops in the city.
      <em>What this means:</em> nothing here has to close or get worse for services to feel stretched. The
      same facilities simply have to serve far more people.
      <span class="foresight-flag__basis">(The biggest fifth of drops starts at
      ${_0(citywide.service_erosion_p80)} points.)</span>`;
  }

  if (flag === "projected_shortfall") {
    return `Once the extra people arrive, this ward's Accessibility Score would be
      ${_0(service.projected_accessibility_score)} out of 100, among the worst-served fifth of wards.
      <em>What this means:</em> without new facilities it ends up one of the most poorly served parts of the
      city, whatever its score looks like today.
      <span class="foresight-flag__basis">(The worst fifth is below ${_0(citywide.projected_accessibility_p20)}.)</span>`;
  }

  if (flag === "slips_behind") {
    return `Today this ward is better served than most (${_0(service.accessibility_score)}, against a middle value
      of ${_0(citywide.current_accessibility_median)}). After growth it would be worse served than most
      (${_0(service.projected_accessibility_score)}, against ${_0(citywide.projected_accessibility_median)}).
      <em>What this means:</em> it looks fine on today's map and won't be. Today's scores alone can't show
      this. ${citywide.counts.slips_behind} of 198 wards are in the same position.`;
  }

  const categoryFlag = flag.match(/^(schools|public_hospitals|private_hospitals|parks|transport)_shortfall$/);
  if (categoryFlag) {
    const key = categoryFlag[1];
    const cat = f.categories.find((c) => c.category === key);
    if (!cat) return `This ward is likely to end up among the worst-served fifth of wards for ${key}.`;
    const noun = FORESIGHT_CATEGORY_NOUNS[key];
    return `${noun.access} access would fall from ${_0(cat.score)} to ${_0(cat.projected_score)} out of 100,
      among the worst-served fifth of wards for ${noun.plural}.
      <em>What this means:</em> a specific gap that building can fix: this ward needs new ${noun.plural} to keep
      up with the people arriving.
      <span class="foresight-flag__basis">(The worst fifth is below ${_0(citywide.category_projected_p20[key])}.)</span>`;
  }

  return `Flagged as <code>${flag}</code>.`;
}

// Shown for the roughly half of wards that trip nothing. An empty list is a
// real result, and means something narrower than "this ward is fine".
function foresightNoFlagsNote(f) {
  return `Nothing flagged. This ward isn't expected to grow unusually fast, and isn't expected to end up
    among the worst served. That doesn't mean it's well served today: the Accessibility Score above
    answers that.`;
}
