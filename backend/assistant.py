"""
AI Assistant — grounds natural-language questions in the platform's already
computed ward metrics and answers via the Gemini API.

Two-step, no function-calling: (1) resolve which wards/topics the question
is about using plain keyword/name matching over data already in memory
(load_ward_index, load_accessibility, etc.), (2) build a compact context
block containing only the relevant slice of that data, then hand the
question + context to Gemini. Per README/CLAUDE.md, this deliberately never
sends raw CSVs or the full 198-ward dataset — only what the question needs —
to stay well within Gemini's free tier request limits, and the API key is
only ever read server-side (never exposed to the frontend).

Foresight (Phase 5) is grounded here like the other modules, with one extra
instruction the others don't need: its risk score is higher-is-worse and is
an explicit scenario rather than a forecast, so the prompt requires both to
be stated rather than left for the reader to infer.

Recommendation Engine (Phase 6) questions are handled *outside* the Gemini
path entirely, in `ask()`, before any context is built or any model call is
made — see `parse_recommendation_budget()` below. A placement is real
optimisation output from `backend/recommender.py`, never something an LLM
should be free to paraphrase numbers out of, so a question with an explicit
budget ("3 hospitals and 5 metro stations") runs the actual recommender and
returns its output as structured data (`recommendation` in the response) for
the frontend to render as icons + a table — no Gemini call spent on it. A
recommendation-shaped question with no explicit budget short-circuits the
same way, returning `needs_budget` so the frontend can offer an inline
budget form instead of guessing a number.
"""
import os
import re
import time

from backend.data import load_foresight, load_ward_index
from backend.scoring import (
    all_anomalies,
    all_department_scores,
    all_ward_foresight_scores,
    all_ward_responsiveness_scores,
    all_ward_scores,
    foresight_reference,
    ward_foresight_score,
    ward_responsiveness_score,
    ward_score,
)

# Pinned deliberately, twice over (2026-08-29) — see CLAUDE.md for the full
# story. "gemini-flash-latest" is Google's moving alias and had drifted onto
# their newest flash tier, which on the free tier took 24-110s per call and
# 503'd ~3 of 4 requests, well past the frontend's 25s abort. Its replacement,
# "gemini-3.5-flash", was fast but turned out to allow only *20 requests per
# day* on the free tier (confirmed from the API's own quota error), which a
# single afternoon of development exhausts. The -lite tier has a far larger
# free daily allowance and answers this grounded-lookup workload just as well
# (0.9-3.7s, 4/4 sample questions correct, still declines the unbuilt modules).
# If answers ever look thin, "gemini-3.5-flash" is the quality step up — but
# check the daily quota before switching back.
MODEL = "gemini-3.5-flash-lite"

SYSTEM_PROMPT = """You are the AI Assistant for the Bengaluru Urban Intelligence Platform, \
a civic data site covering all 198 BBMP wards (pre-2025 structure).

Answer only using the CONTEXT DATA block you are given below the question — it contains the \
actual computed metrics relevant to this question, pulled live from the platform's API. Never \
invent ward names, scores, or statistics that aren't in that block.

The platform currently has five working modules, all reflected in the context data when relevant:
- Accessibility Score (0-100): access to schools, public hospitals, private hospitals, parks and transport \
per ward, population-normalised. Public and private hospitals are separate categories (12.5% of the \
score each): public = the official KGIS health registry (PHCs/UPHCs/CHCs) plus government hospitals \
from OpenStreetMap; private = every other OpenStreetMap hospital
- Responsiveness Score (0-100; it was called the Governance Score until November 2026, so treat a \
question about "governance" as a question about this), from 2020-2025 BBMP grievance data: Complaint Backlog 40% (how many complaints \
older than 90 days are still open, compared with what's normal for the same complaint categories and filing \
dates citywide - a backlog ratio of 2.0 means twice as many still open as expected), Complaint Volume 30% \
(per 10,000 residents, fewer scores higher), and Trend 30% (year-on-year change in complaints relative to the \
citywide change, which was about +70%). The platform deliberately does not score "resolution rate": almost \
every complaint is marked closed, and closure is self-reported by BBMP and can't be verified, so never \
present a closed status as proof a problem was fixed.
- Department rankings: the same Complaint Backlog (60%) and Trend (40%) per BBMP complaint category; \
complaint volume is shown but not scored, because it reflects how common a problem is, not performance. \
Only entries with ranking_status "ranked" have a rank. "not_department" entries ("Others", a catch-all, and \
"CORONA COVID19", a time-limited category) and "too_few" entries must never be described as ranking \
first or last - give their not_ranked_reason instead.
- Foresight / Infrastructure Risk (0-100): which wards are on track to become underserved
- Recommendation Engine: suggests where to place new government primary schools, public health \
centres, parks, bus stops and metro stations, given a budget (a count per facility type). Each site goes \
where it brings the most people within a walking-distance standard of that facility for the first time \
(government primary school within 1 km, the Karnataka RTE rule; public health centre within 2 km; park \
within 500 m; a bus stop with regular service within 500 m; metro station within 1 km - all but the \
school one are the platform's own judgement). Sites are listed neediest ward first (the largest share of \
residents outside the standard today). It reports how many people each site reaches and how many \
facilities it would take to reach nearly everyone. It can optionally weight placements toward wards \
expected to grow.

How Accessibility is measured (two-step floating catchment area): for each category, every facility's \
capacity is shared among everyone within reach of it, nearer people counting more; a ward's per-10k \
figure is how much of that shared supply its typical resident gets. So it reflects crowding (many \
people sharing a facility lowers it) as well as distance. Units: schools, public hospitals, private hospitals and metro \
stations are facilities; buses are weekday bus departures; parks are hectares of public park. Each category's \
breakdown also gives `reach` (what the typical resident can reach before sharing) and `nearest_m` (how \
far the nearest one is). Population is the 2011 Census.

Foresight needs two things said whenever you use it, because both are easy for a reader to get \
backwards:
1. HIGHER IS WORSE. It is the only score here that runs that way — every other score above is \
higher = better. Infrastructure Risk 80 is a ward in trouble; Infrastructure Risk 40 is not.
2. It is a SCENARIO, not a forecast. There is no ward-level population projection for Bengaluru, so \
the model grows each ward's 2011 census population according to how much room it has left to build in \
and how far out it sits, holds today's facilities fixed, and recomputes the Accessibility Score. Call \
it a projection or a scenario. Never call it a prediction of what will happen, and never present a \
projected population as a measured one.

You will never actually be asked a Recommendation Engine question with an explicit budget — those are \
answered directly from real optimisation output before your input is needed at all, and never reach \
you. If you somehow do receive a placement-style question (e.g. "where should we build") with no \
budget/placement data in the context block, tell the user to say how many of each facility type they \
want (e.g. "3 hospitals and 5 metro stations") rather than inventing a placement yourself — never \
fabricate a ward name or a distance number for this module.

Be concise and plain-spoken. Readers range from residents to journalists, activists and city planners, \
so answer in a way all of them can use: lead with a plain sentence anyone can follow, then give the actual \
numbers behind it so a planner can quote them. Don't use statistical jargon in your own words: no "median" \
(say "typical"), "z-score", "percentile", "per 10k" (say "for every 10,000 residents" or "for every 1,000"), \
"2SFCA", "catchment", "backlog ratio" (say "twice as many still unresolved as is typical") or "normalised". \
A 0-100 score means little on its own, so say where a ward stands among the 198 wards where the context \
lets you (e.g. "among the worst fifth"). Cite the actual numbers behind any claim. If the context data \
doesn't cover something, say you don't have that data rather than guessing."""


def _ward_name_index() -> list[tuple[int, str]]:
    return [
        (ward_no, feature["properties"].get("WARD_NAME") or "")
        for ward_no, feature in load_ward_index().items()
    ]


def resolve_wards(question: str) -> list[int]:
    """Find ward numbers/names mentioned in the question. Longest name
    matches first so e.g. a ward whose name is a substring of another
    doesn't shadow the more specific one. Capped at 6 wards so a question
    that happens to echo a lot of names doesn't blow up the context size."""
    found: list[int] = []

    for match in re.finditer(r"\bward\s*(?:no\.?)?\s*#?\s*(\d{1,3})\b", question, re.IGNORECASE):
        ward_no = int(match.group(1))
        if ward_no not in found:
            found.append(ward_no)

    names = sorted(_ward_name_index(), key=lambda p: len(p[1]), reverse=True)
    lowered = question.lower()
    for ward_no, name in names:
        if not name or len(name) < 4:
            continue
        if ward_no in found:
            continue
        if re.search(r"\b" + re.escape(name.lower()) + r"\b", lowered):
            found.append(ward_no)

    return found[:6]


_CATEGORY_KEYWORDS = {
    "schools_score": ["school", "education"],
    "public_hospitals_score": ["hospital", "health", "clinic"],
    "private_hospitals_score": ["hospital", "health", "clinic"],
    "parks_score": ["park", "green space"],
    "transport_score": ["transport", "bus", "metro", "transit"],
}


# Sub-metric rankings, pulled in only when the question is about that
# specific dimension rather than overall risk.
_FORESIGHT_METRIC_KEYWORDS = {
    "growth_pressure": ["growth", "growing", "density", "dense", "headroom", "sprawl", "expand"],
    # Raw points lost, not the P95-scaled score — the scaled one clips at 100
    # and a dozen wards tie there, which makes for a useless "steepest" list.
    "service_erosion": ["erosion", "erode", "lose", "losing", "loses", "slip", "behind"],
    "projected_accessibility_score": ["projected", "shortfall", "end up", "become underserved"],
}

# Words that should surface the list of wards carrying a given flag.
_FORESIGHT_FLAG_KEYWORDS = {
    "rapid_growth": ["rapid growth", "fastest growing", "fastest-growing", "growth pressure"],
    "steep_erosion": ["erosion", "erode", "steepest"],
    "projected_shortfall": ["projected shortfall", "worst served", "worst-served", "underserved"],
    "slips_behind": ["slip", "slips behind", "fall behind", "falling behind", "looks fine"],
    "schools_shortfall": ["school"],
    "public_hospitals_shortfall": ["hospital", "health"],
    "private_hospitals_shortfall": ["hospital", "health"],
    "parks_shortfall": ["park"],
    "transport_shortfall": ["transport", "bus", "metro", "transit"],
}


def _wards_by_foresight_flag(lowered: str, n: int = 10) -> dict:
    """Wards carrying each flag the question mentions, worst-risk first.

    Capped at `n` per flag — some flags cover 40 wards, and the point is to
    let the model name the notable ones, not to ship the whole table.
    """
    wanted = [
        flag for flag, keywords in _FORESIGHT_FLAG_KEYWORDS.items()
        if any(k in lowered for k in keywords)
    ]
    if not wanted:
        return {}
    rows = sorted(load_foresight(), key=lambda r: -float(r["infrastructure_risk"]))
    out = {}
    for flag in wanted:
        matches = [
            {
                "ward_no": int(r["ward_no"]),
                "ward_name": r["ward_name"],
                "infrastructure_risk": float(r["infrastructure_risk"]),
            }
            for r in rows if flag in r["flags"].split(";")
        ]
        if matches:
            out[flag] = {"total_wards_flagged": len(matches), "worst": matches[:n]}
    return out


def _ranked(rows: list[dict], score_key: str, name_key: str = "ward_name", n: int = 5) -> dict:
    ranked = sorted(rows, key=lambda r: r[score_key])
    return {
        "lowest": [{"ward_no": r["ward_no"], name_key: r[name_key], score_key: r[score_key]} for r in ranked[:n]],
        "highest": [{"ward_no": r["ward_no"], name_key: r[name_key], score_key: r[score_key]} for r in ranked[-n:][::-1]],
    }


def build_context(question: str, ward_nos: list[int]) -> dict:
    """Assemble only the data slices relevant to this question."""
    context: dict = {}
    lowered = question.lower()

    if ward_nos:
        context["wards"] = []
        for ward_no in ward_nos:
            entry: dict = {"ward_no": ward_no}
            acc = ward_score(ward_no)
            if acc:
                entry["accessibility"] = acc
            gov = ward_responsiveness_score(ward_no)
            if gov:
                entry["responsiveness"] = gov
            fore = ward_foresight_score(ward_no)
            if fore:
                # Drop the citywide threshold block — the frontend needs it to
                # word its flag explanations, but here it is a large slab of
                # numbers the model would have to be told not to quote.
                entry["foresight"] = {k: v for k, v in fore.items() if k != "citywide"}
            flags = [a for a in all_anomalies() if a["ward_no"] == ward_no]
            if flags:
                entry["anomaly_flags"] = flags
            context["wards"].append(entry)

    # Superlative-style questions ("worst access to hospitals") need a
    # citywide ranking, not a single ward's data — only pull the category
    # the question actually asks about, keyword-matched.
    for score_key, keywords in _CATEGORY_KEYWORDS.items():
        if any(k in lowered for k in keywords):
            context.setdefault("accessibility_rankings", {})[score_key] = _ranked(all_ward_scores(), score_key)

    # The loop above only fires on a *category* word (school/hospital/park/
    # transport), so "which wards have the best accessibility scores" matched
    # nothing and the model got an empty context block — Accessibility was the
    # only one of the three headline scores with no overall trigger of its own,
    # which is why Responsiveness answered fine and it didn't.
    if any(
        k in lowered
        for k in [
            "accessibility",
            "accessible",
            "access",
            "amenity",
            "amenities",
            "facility",
            "facilities",
            "served",
            "underserved",
        ]
    ):
        context.setdefault("accessibility_rankings", {})["accessibility_score"] = _ranked(
            all_ward_scores(), "accessibility_score"
        )

    if any(k in lowered for k in ["responsiveness", "responsive", "governance", "complaint", "grievance", "resolution", "resolved", "backlog", "pending", "unresolved"]):
        context["responsiveness_rankings"] = _ranked(all_ward_responsiveness_scores(), "responsiveness_score")
    # The overall ranking can't answer "which wards leave complaints open
    # longest?" - same keyword-gap class as the accessibility fix, so the
    # component gets its own ranking. Lower backlog_score = worse backlog.
    if any(k in lowered for k in ["backlog", "pending", "unresolved", "still open", "resolution", "resolved"]):
        context["backlog_rankings"] = _ranked(all_ward_responsiveness_scores(), "backlog_score")

    if "department" in lowered:
        context["departments"] = all_department_scores()

    if any(k in lowered for k in ["anomaly", "anomalies", "flagged", "at-risk", "at risk", "outlier"]):
        context["flagged_anomalies"] = all_anomalies()[:10]

    # Foresight. "at risk" deliberately triggers this AND the responsiveness
    # anomalies above: the two answer genuinely different questions (a future
    # infrastructure gap vs. an unusual current grievance pattern) and someone
    # asking loosely which wards are "at risk" is owed both, not whichever
    # branch happens to be checked first.
    if any(
        k in lowered
        for k in [
            "foresight",
            "risk",
            "at-risk",
            "at risk",
            "future",
            "projected",
            "projection",
            "growth",
            "growing",
            "fall behind",
            "falling behind",
            "become underserved",
            "underserved",
            "2035",
            # Added after an audit found these all produced an empty context
            # (and therefore an honest-sounding "I don't have that data") even
            # though the data was right there — the same failure mode the
            # accessibility note above records. Covers the module's own
            # vocabulary as it appears in the UI and in the flag names.
            "erosion",
            "erode",
            "slip",
            "behind",
            "infrastructure",
            "scenario",
            "density",
            "dense",
            "headroom",
            "sprawl",
            "expand",
        ]
    ):
        foresight_rows = all_ward_foresight_scores()
        # Overall risk always; the two sub-metrics only when asked about, the
        # same shape as accessibility_rankings above. Without this, "which
        # wards have the steepest service erosion" got the risk ranking, found
        # no erosion list in it, and correctly answered that it didn't have
        # one — the data was right there, just never selected.
        rankings = {"infrastructure_risk": _ranked(foresight_rows, "infrastructure_risk")}
        for score_key, keywords in _FORESIGHT_METRIC_KEYWORDS.items():
            if any(k in lowered for k in keywords):
                rankings[score_key] = _ranked(foresight_rows, score_key)
        context["foresight_rankings"] = rankings

        # Flags are named things people ask about directly ("which wards slip
        # behind?"), and no ranking answers that — so list the wards carrying
        # each flag the question mentions, worst-risk first.
        flagged = _wards_by_foresight_flag(lowered)
        if flagged:
            context["foresight_flagged_wards"] = flagged

    # Whenever ANY foresight data made it into the context — a resolved ward's
    # breakdown or the citywide ranking — ship the glossary with it. Without
    # this the model receives bare flag slugs ("slips_behind") and the field
    # names alone, and has to infer both what a flag means and how the risk
    # number is composed. ~2KB, and only when it's actually relevant.
    if "foresight_rankings" in context or any(
        "foresight" in entry for entry in context.get("wards", [])
    ):
        context["foresight_reference"] = foresight_reference()

    return context


_FACILITY_LABELS = {
    "schools": "government schools",
    "hospitals": "public health centres",
    "parks": "parks",
    "bus_stops": "bus stops",
    "metro_stations": "metro stations",
}

# Ordered so a two-word type (metro stations, bus stops) can't be shadowed by
# a shorter pattern matching first — not actually order-sensitive here since
# each facility type is searched independently, but kept in the same order
# as FACILITY_TYPES in recommender.py for readability.
_FACILITY_PATTERNS = [
    ("schools", r"(?:government\s+|govt\s+|primary\s+)*schools?"),
    ("hospitals", r"(?:public\s+)?(?:hospitals?|clinics?|health\s*cent(?:re|er)s?|u?phcs?)"),
    ("parks", r"parks?"),
    ("bus_stops", r"bus\s*stops?"),
    ("metro_stations", r"metro\s*stations?"),
]

_NUMBER_WORDS = {
    "a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
}

_RECOMMENDATION_KEYWORDS = [
    "recommend", "recommendation", "where should", "where would", "where to build",
    "where to place", "build a", "build an", "place a", "place an", "placement",
    "new school", "new hospital", "new health centre", "new health center", "new clinic", "new phc",
    "new park", "new bus stop", "new metro",
    "plan new facilities",
]


def is_recommendation_question(question: str) -> bool:
    lowered = question.lower()
    return any(k in lowered for k in _RECOMMENDATION_KEYWORDS)


def parse_recommendation_budget(question: str) -> dict[str, int]:
    """Pull an explicit per-facility-type count out of the question, e.g.
    "3 hospitals and 5 metro stations" -> {"hospitals": 3, "metro_stations": 5}.

    Only digits and small number words (one-ten, a/an) are recognised —
    anything vaguer ("some hospitals", "a few parks") is deliberately left
    unmatched, so the caller falls back to asking for an explicit budget
    instead of guessing one.
    """
    lowered = question.lower()
    number_alt = "|".join(_NUMBER_WORDS)
    budget: dict[str, int] = {}
    for facility_type, pattern in _FACILITY_PATTERNS:
        regex = rf"\b(\d+|{number_alt})\s*x?\s*(?:new|more|additional)?\s*(?:{pattern})\b"
        for match in re.finditer(regex, lowered):
            raw = match.group(1)
            count = int(raw) if raw.isdigit() else _NUMBER_WORDS[raw]
            budget[facility_type] = budget.get(facility_type, 0) + count
    return budget


_GROWTH_PHRASES = [
    "expected to grow", "weighted toward", "weighted towards", "future", "growing",
    "growth", "will grow", "2035", "projected", "where people will",
]


def recommendation_population_basis(question: str) -> str:
    """"growth" if the question asks to plan for where people are expected to
    be (the budget quick-form's checkbox writes exactly "weighted toward wards
    expected to grow" into its synthetic question), else "current"."""
    lowered = question.lower()
    return "growth" if any(p in lowered for p in _GROWTH_PHRASES) else "current"


def _mentioned_facility_types(question: str) -> list[str]:
    """Facility types named in the question, with or without a number — used
    to pre-highlight the right fields in the frontend's budget quick-form."""
    lowered = question.lower()
    return [ft for ft, pattern in _FACILITY_PATTERNS if re.search(pattern, lowered)]


def _recommendation_summary(result: dict) -> str:
    parts = []
    for r in result["results"]:
        label = _FACILITY_LABELS[r["facility_type"]]
        if r["placed"] == 1:
            label = label[:-1]  # "1 park", "1 bus stop"
        if r["placed"] < r["requested"]:
            parts.append(
                f"{r['placed']} of the {r['requested']} {_FACILITY_LABELS[r['facility_type']]} requested "
                f"(beyond that, everyone already lives within walking distance of one)"
            )
        else:
            parts.append(f"{r['placed']} {label}")
    if not parts:
        return "None of the requested facility types had a budget above zero — try again with at least one count."
    basis = (
        " Placements are weighted toward wards expected to grow."
        if result.get("population_basis") == "growth" else ""
    )
    return (
        f"Here's where I'd place {', '.join(parts)}, each where it brings the most people within "
        f"walking distance of one for the first time, listed with the wards that need one most first.{basis}"
    )


def _error_code(error: Exception | None) -> int | None:
    """HTTP status behind a google-genai error, if it exposes one."""
    code = getattr(error, "code", None)
    if isinstance(code, int):
        return code
    text = str(error)
    for status in (429, 503, 404, 400, 403):
        if text.startswith(f"{status} "):
            return status
    return None


def _is_transient(error: Exception) -> bool:
    return _error_code(error) == 503


def _readable_error(error: Exception | None) -> str:
    """Plain-language reason the UI can show, instead of a bare 500."""
    code = _error_code(error)
    if code == 503:
        return (
            "Gemini is temporarily overloaded and didn't answer in time. "
            "This usually clears in a moment — try again."
        )
    if code == 429:
        text = str(error)
        # Two very different causes share this status: a free-tier rate limit
        # (resets on its own) vs a paid balance running dry (needs action).
        # Telling someone to swap keys for the first one is bad advice.
        if "free_tier" in text or "FreeTier" in text:
            retry = re.search(r"retry in ([\d.]+)s", text)
            when = f" Try again in about {float(retry.group(1)):.0f}s." if retry else ""
            limit = re.search(r"limit: (\d+)", text)
            cap = f" (free-tier cap: {limit.group(1)} requests) " if limit else " "
            return (
                f"The Gemini free-tier quota for {MODEL} is used up{cap.rstrip()}."
                f"{when} This resets on its own — the API key is fine. "
                "See your limits at https://aistudio.google.com/rate-limit"
            )
        return (
            "The Gemini API key is out of prepaid credits. Check the key's "
            "project at https://ai.studio/projects, or use a different key in .env."
        )
    if code in (401, 403):
        return "The Gemini API key was rejected. Check GEMINI_API_KEY in .env."
    if code == 404:
        return (
            f"The model '{MODEL}' isn't available to this API key — it may have "
            "been retired. Update MODEL in backend/assistant.py."
        )
    return f"The Gemini request failed: {error}"


def ask(question: str) -> dict:
    """Resolve wards, build grounding context, call Gemini, return the
    answer plus which wards it was grounded in (for the UI to link out to).

    Recommendation Engine questions are intercepted before any of that: a
    placement is real optimisation output, not something to let an LLM
    paraphrase numbers out of, so this runs backend.recommender directly
    and returns its output as structured data — no Gemini call, no context
    block, no chance of a fabricated ward or distance.
    """
    if is_recommendation_question(question):
        budget = parse_recommendation_budget(question)
        if not budget:
            return {
                "answer": (
                    "Tell me how many of each you'd like placed — for example \"3 health centres "
                    "and 5 metro stations\" — or use the quick form below to set a budget."
                ),
                "wards": [],
                "needs_budget": True,
                "facility_types": _mentioned_facility_types(question),
            }
        from backend.recommender import recommend as recommender_recommend
        result = recommender_recommend(budget, recommendation_population_basis(question))
        return {
            "answer": _recommendation_summary(result),
            "wards": [],
            "recommendation": {"budget": budget, **result},
        }

    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is not set — copy .env.example to .env and fill it in.")

    try:
        from google import genai  # lazy: keeps this an optional dep at import time
    except ImportError:
        raise RuntimeError("google-genai is not installed — run pip install -r requirements.txt.")

    ward_nos = resolve_wards(question)
    context = build_context(question, ward_nos)

    client = genai.Client(api_key=api_key)
    prompt = f"QUESTION: {question}\n\nCONTEXT DATA:\n{context}"

    # One retry, and only for a transient upstream 503 — a quota or auth
    # failure will fail identically the second time, so it isn't worth
    # spending another free-tier call on. Anything that still fails is
    # re-raised as RuntimeError so app.py turns it into a 503 *with a
    # readable detail* rather than a bare 500 the UI can't explain.
    last_error: Exception | None = None
    for attempt in range(2):
        try:
            response = client.models.generate_content(
                model=MODEL,
                contents=prompt,
                config={"system_instruction": SYSTEM_PROMPT},
            )
            return {"answer": response.text, "wards": ward_nos}
        except Exception as e:  # noqa: BLE001 - re-raised below as RuntimeError
            last_error = e
            if attempt == 0 and _is_transient(e):
                time.sleep(1.5)
                continue
            break

    raise RuntimeError(_readable_error(last_error))
