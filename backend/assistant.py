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

Phase 5 (Foresight) and Phase 6 (Recommendation Engine) don't exist yet, so
this module never fabricates risk scores or placement suggestions — the
system prompt tells Gemini to say so plainly instead of guessing.
"""
import os
import re

from backend.data import load_ward_index
from backend.scoring import (
    all_anomalies,
    all_department_scores,
    all_ward_governance_scores,
    all_ward_livability_scores,
    all_ward_scores,
    ward_governance_score,
    ward_livability_score,
    ward_score,
)

MODEL = "gemini-flash-latest"

SYSTEM_PROMPT = """You are the AI Assistant for the Bengaluru Urban Intelligence Platform, \
a civic data site covering all 198 BBMP wards (pre-2025 structure).

Answer only using the CONTEXT DATA block you are given below the question — it contains the \
actual computed metrics relevant to this question, pulled live from the platform's API. Never \
invent ward names, scores, or statistics that aren't in that block.

The platform currently has three working modules, all reflected in the context data when relevant:
- Accessibility Score (0-100): schools/hospitals/parks/transport access per ward, population-normalised
- Governance Score (0-100): resolution rate, complaint volume, and trend from 2020-2025 grievance data
- Livability Score (0-100): the average of Accessibility and Governance

Two modules described in the platform's README are NOT built yet: Foresight (population-growth risk \
flags) and the Recommendation Engine (facility placement suggestions). If a question needs either of \
those, say plainly that module isn't built yet rather than guessing or fabricating a risk score or a \
placement recommendation. If the question is partly answerable from Accessibility/Governance/Livability \
data, answer that part and then note what's missing.

Be concise and plain-spoken (a journalist or citizen is reading this, not an analyst). Cite the actual \
numbers behind any claim. If the context data doesn't cover something, say you don't have that data \
rather than guessing."""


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
    "hospitals_score": ["hospital", "health", "clinic"],
    "parks_score": ["park", "green space"],
    "transport_score": ["transport", "bus", "metro", "transit"],
}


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
            liv = ward_livability_score(ward_no)
            if liv:
                entry["livability"] = liv
            acc = ward_score(ward_no)
            if acc:
                entry["accessibility"] = acc
            gov = ward_governance_score(ward_no)
            if gov:
                entry["governance"] = gov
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

    if any(k in lowered for k in ["governance", "complaint", "grievance", "resolution"]):
        context["governance_rankings"] = _ranked(all_ward_governance_scores(), "governance_score")

    if any(k in lowered for k in ["livability", "livable", "quality of life", "overall"]):
        context["livability_rankings"] = _ranked(all_ward_livability_scores(), "livability_score")

    if "department" in lowered:
        context["departments"] = all_department_scores()

    if any(k in lowered for k in ["anomaly", "anomalies", "flagged", "at-risk", "at risk", "outlier"]):
        context["flagged_anomalies"] = all_anomalies()[:10]

    return context


def ask(question: str) -> dict:
    """Resolve wards, build grounding context, call Gemini, return the
    answer plus which wards it was grounded in (for the UI to link out to)."""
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
    response = client.models.generate_content(
        model=MODEL,
        contents=f"QUESTION: {question}\n\nCONTEXT DATA:\n{context}",
        config={"system_instruction": SYSTEM_PROMPT},
    )

    return {"answer": response.text, "wards": ward_nos}
