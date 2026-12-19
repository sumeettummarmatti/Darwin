"""The checker for a report spec. Code, not a model, decides whether a spec may run.

A spec is a small JSON object over an allow-list:

    {"report": "attrition", "group_by": "department",
     "filters": {"department": ["ENG"], "location": [], "grade": [], "date_from": "2026-01-01", "date_to": "2026-12-31"}}

`allowed` comes from policies/reports.v1.yaml (report names, their dimensions and filters) plus the values
that exist in the data (department, location and grade codes). Anything outside it is refused with a
reason: an unknown report, an extra key (such as "sql"), a filter the report does not take, a value
that does not exist, a malformed date. There is no SQL anywhere: the spec only selects from a menu.

Used by the report_query skill (to check the model's answer) and by the reports API (again, before any
spec runs, wherever it came from).
"""

from __future__ import annotations

import re
from typing import Any

SPEC_KEYS = {"report", "group_by", "filters"}
LIST_FILTERS = ("department", "location", "grade")
DATE_FILTERS = ("date_from", "date_to")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def check_spec(raw: Any, allowed: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
    """Return (clean spec, []) when the spec is allowed, else (None, [reasons])."""
    problems: list[str] = []
    if not isinstance(raw, dict):
        return None, ["the answer is not a report spec (expected a JSON object)"]
    extra = sorted(set(raw) - SPEC_KEYS)
    if extra:
        problems.append(f"unexpected field(s) {extra}: a spec may only name report, group_by and filters")

    reports = allowed.get("reports") or {}
    report = raw.get("report")
    if not isinstance(report, str) or report not in reports:
        problems.append(f"'{report}' is not one of the standard reports")
        return None, problems
    entry = reports[report]

    group_by = raw.get("group_by")
    if group_by in ("", "none"):
        group_by = None
    dims = list(entry.get("dimensions") or [])
    if group_by is not None and group_by not in dims:
        problems.append(f"{report} cannot be grouped by '{group_by}'")
    if group_by is None and dims:
        group_by = dims[0]

    filters_in = raw.get("filters") if raw.get("filters") is not None else {}
    if not isinstance(filters_in, dict):
        problems.append("filters must be an object")
        filters_in = {}
    allowed_filters = set(entry.get("filters") or [])
    values = allowed.get("values") or {}
    clean: dict[str, Any] = {name: [] for name in LIST_FILTERS if name in allowed_filters}
    for name, value in filters_in.items():
        if name not in allowed_filters:
            if value not in (None, "", []):
                problems.append(f"{report} cannot be filtered by '{name}'")
            continue
        if name in LIST_FILTERS:
            items = value if isinstance(value, list) else ([] if value in (None, "") else [value])
            known = set(values.get(name) or [])
            bad = [v for v in items if not isinstance(v, str) or v not in known]
            if bad:
                problems.append(f"{name} {bad} does not exist")
            clean[name] = sorted({v for v in items if isinstance(v, str) and v in known})
        elif name in DATE_FILTERS:
            if value in (None, ""):
                continue
            if not isinstance(value, str) or not _DATE.match(value):
                problems.append(f"{name} must be a date like 2026-04-01")
            else:
                clean[name] = value
    if clean.get("date_from") and clean.get("date_to") and clean["date_from"] > clean["date_to"]:
        problems.append("date_from is after date_to")
    if problems:
        return None, problems
    return {"report": report, "group_by": group_by, "filters": clean}, []
