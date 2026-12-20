"""Deterministic stand-in for the tier-1 model: keyword matching over the allow-list it was given.

It is the offline answer under the simulator profile, and the same shape a real model must return.
Like a real model it only proposes; spec_check.py decides whether the proposal may run.
"""

import re
from datetime import date

# Words that point at a report. First match wins, so the more specific phrases come first.
REPORT_WORDS = [
    ("exit_fnf", ("f&f", "fnf", "full and final", "settlement")),
    ("onboarding_time", ("onboarding", "ready", "joiner ready", "get ready")),
    ("open_approvals", ("approval", "approvals", "pending decision", "waiting")),
    ("automation_cost", ("automation", "automated", "cost per", "cost of each", "rupee", "₹")),
    ("attrition", ("attrition", "turnover", "churn", "quit", "resign")),
    ("leave_usage", ("leave", "leaves", "time off", "holiday")),
    ("attendance_hours", ("attendance", "arrive late", "late arrivals", "hours at work", "working hours")),
    ("goal_progress", ("goals", "goal progress")),
    ("review_stages", ("reviews", "review stage", "appraisals")),
    ("movements", ("joiner", "joiners", "joined", "leaver", "leavers", "left", "hired", "by month", "monthly")),
    ("headcount", ("headcount", "head count", "how many people", "how many employees", "staff", "people")),
]
DIMENSION_WORDS = {"department": ("department", "team", "function"), "location": ("location", "city", "office", "site"),
                   "grade": ("grade", "level", "band")}


def _words(text):
    return " " + " ".join(re.findall(r"[a-z0-9&₹]+", text.lower())) + " "


def _has(text, phrase):
    return f" {phrase} " in text or (not phrase.isalnum() and phrase in text)


def _dates(text, today):
    year = today.year
    if _has(text, "last year"):
        return f"{year - 1}-01-01", f"{year - 1}-12-31"
    if _has(text, "this year"):
        return f"{year}-01-01", today.isoformat()
    match = re.search(r" (20\d\d) ", text)
    if match:
        return f"{match.group(1)}-01-01", f"{match.group(1)}-12-31"
    return None, None


def respond(payload, tier):
    allowed = payload.get("args.allowed") or {}
    text = _words(payload.get("args.question") or "")
    reports = allowed.get("reports") or {}
    report, hits = "headcount", 0
    for name, phrases in REPORT_WORDS:
        if name in reports and any(_has(text, p) for p in phrases):
            report, hits = name, 1
            break
    entry = reports.get(report) or {}
    group_by = None
    for dim, phrases in DIMENSION_WORDS.items():
        if dim in (entry.get("dimensions") or []) and any(_has(text, p) for p in phrases):
            group_by = dim
            break
    filters = {}
    labels = allowed.get("labels") or {}
    for dim, codes in (allowed.get("values") or {}).items():
        if dim not in (entry.get("filters") or []):
            continue
        chosen = [c for c in codes if _has(text, c.lower()) or _has(text, str(labels.get(dim, {}).get(c, "")).lower())]
        if chosen:
            filters[dim] = chosen
    if "date_from" in (entry.get("filters") or []):
        today = date.fromisoformat(allowed.get("today") or date.today().isoformat())
        start, end = _dates(text, today)
        if start:
            filters["date_from"], filters["date_to"] = start, min(end, today.isoformat())
    title = entry.get("title", report)
    return {
        "spec": {"report": report, "group_by": group_by, "filters": filters},
        "explanation": f"You asked about {title.lower()}" + (f", grouped by {group_by}" if group_by else "") + ".",
        "confidence": 0.85 if hits else 0.3,
    }
