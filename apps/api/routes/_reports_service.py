"""Reports: standard reports computed from the database, each one drillable to its rows and exportable.

Nothing here is a stored number. Every report is recomputed from the HR record, workflow runs, the human
queue and the metrics module each time it is asked for, so a figure cannot drift from what happened.

* The catalogue, who may look, who sees names, k_min and the approval age buckets: policies/reports.v1.yaml.
* People are read only through `_org_dimensions` (one adapter per dimension), so the org model can replace
  today's person attributes without touching this file.
* A spec — from the filter builder, a saved report or "ask a question" — always passes `check_spec` first.

The leading underscore keeps the route loader from treating this file as a route module.
"""
from __future__ import annotations

import csv
import io
from collections import defaultdict
from datetime import date, timedelta
from typing import Any

from apps.api.auth import role_label
from apps.api.routes import _attendance_service as attendance
from apps.api.routes import _goal_progress_service as goal_progress
from apps.api.routes import _org_dimensions as org
from apps.api.routes import _payroll_service as payroll
from apps.api.routes import _recruitment_service as recruitment
from apps.api.routes import _ticket_service as tickets
from apps.api.routes import _together_service as together
from apps.api.routes import performance
from core import metrics
from core.audit import AuditEntry
from core.clock import new_id, parse_ts
from core.db import dumps, loads
from skills.report_query.spec_check import LIST_FILTERS, check_spec

PACK = "reports"
TOO_FEW = "too few to show"
LEAVE_AHEAD_DAYS = 90        # leave already booked for the coming weeks counts too (display window, not policy)

SCHEMA = """
CREATE TABLE IF NOT EXISTS reports_saved (
    id TEXT PRIMARY KEY, user_id TEXT NOT NULL, name TEXT NOT NULL, spec TEXT NOT NULL, created_at TEXT NOT NULL
)
"""


class ReportError(Exception):
    def __init__(self, message: str, status: int = 400, why: dict[str, Any] | None = None):
        super().__init__(message)
        self.status = status
        self.why = why or {}


# ── policy ──────────────────────────────────────────────────────────────────────

def pack(k: Any) -> Any:
    return k.registry.pack(PACK, k.clock.today())


def access(k: Any, user: dict[str, Any]) -> dict[str, Any]:
    """May this person open reports, and do they see names? Decided by the pack, per role."""
    rules = pack(k)
    may_view = sees_names = False
    rule_ids: list[str] = []
    for role in user.get("roles") or []:
        d = rules.evaluate({"role": role})
        may_view = may_view or bool(d.outputs.get("may_view"))
        sees_names = sees_names or bool(d.outputs.get("sees_names"))
        rule_ids = d.rule_ids
    return {"may_view": may_view, "sees_names": sees_names, "pack": rules.ref, "rule_ids": rule_ids}


def require_view(k: Any, user: dict[str, Any]) -> dict[str, Any]:
    a = access(k, user)
    if not a["may_view"]:
        roles = pack(k).tables["may_view"]["roles"]
        raise ReportError(f"Reports are for {', '.join(r.replace('_', ' ') for r in roles)}. Rule RP-004 in {a['pack']}.", 403,
                          {"rule": "RP-004", "pack": a["pack"], "needs_roles": roles})
    return a


def _show_number(k: Any, report: str, group_size: int) -> bool:
    return bool(pack(k).evaluate({"report": report, "group_size": group_size}).outputs.get("show_number"))


# ── the people in view ──────────────────────────────────────────────────────────

def _person_row(p: dict[str, Any]) -> dict[str, Any]:
    return {
        "person_id": p["id"], "name": p["display_name"],
        "department": org.dimension_of(p, "department"), "location": org.dimension_of(p, "location"),
        "grade": org.dimension_of(p, "grade"), "status": org.status_of(p),
        "joined": org.joined_on(p), "left": org.left_on(p),
    }


def people(k: Any, user: dict[str, Any], filters: dict[str, Any]) -> list[dict[str, Any]]:
    """Employees the user may see, narrowed by department / location / grade filters."""
    out = []
    for p in org.employees(k):
        if not org.in_scope(p, user):
            continue
        row = _person_row(p)
        if any(filters.get(f) and row[f] not in filters[f] for f in LIST_FILTERS):
            continue
        out.append(row)
    return out


def may_open(k: Any, user: dict[str, Any], report: str) -> bool:
    """Some reports are for fewer people than the Reports screen itself."""
    roles = pack(k).tables["only_for"].get(report)
    return roles is None or bool(set(roles) & set(user.get("roles") or []))


def allowed(k: Any, user: dict[str, Any]) -> dict[str, Any]:
    """The allow-list a spec is checked against: the pack's catalogue plus the codes that exist in view."""
    in_view = [_person_row(p) for p in org.employees(k) if org.in_scope(p, user)]
    values = {dim: sorted({r[dim] for r in in_view if r[dim]}) for dim in LIST_FILTERS}
    labels = {dim: {v: org.label_of(dim, v) for v in vals} for dim, vals in values.items()}
    reports = {name: {"title": e["title"], "dimensions": list(e["dimensions"]), "filters": list(e["filters"])}
               for name, e in pack(k).tables["reports"].items() if may_open(k, user, name)}
    return {"reports": reports, "values": values, "labels": labels, "today": k.clock.today()}


def _period(k: Any, filters: dict[str, Any], ahead_days: int = 0) -> tuple[str, str]:
    """The date range: the filters' dates, else the last twelve months (plus `ahead_days` for booked leave)."""
    today = date.fromisoformat(k.clock.today())
    start = filters.get("date_from") or (today.replace(day=1) - timedelta(days=334)).replace(day=1).isoformat()
    end = filters.get("date_to") or (today + timedelta(days=ahead_days)).isoformat()
    return start, end


# ── running a report ────────────────────────────────────────────────────────────

def run(k: Any, user: dict[str, Any], raw_spec: Any) -> dict[str, Any]:
    """Check a spec, then compute the report. Returns columns, rows and how each row drills down."""
    a = require_view(k, user)
    asked = raw_spec.get("report") if isinstance(raw_spec, dict) else None
    if isinstance(asked, str) and not may_open(k, user, asked):
        roles = pack(k).tables["only_for"][asked]
        raise ReportError(f"This report is for {', '.join(role_label(r) for r in roles)}.", 403, {"pack": a["pack"], "needs_roles": roles})
    spec, problems = check_spec(raw_spec, allowed(k, user))
    if spec is None:
        raise ReportError("This report spec isn't allowed: " + "; ".join(problems), 422, {"problems": problems})
    report = spec["report"]
    result = REPORTS[report](k, user, spec)
    title = pack(k).tables["reports"][report]["title"]
    return {"spec": spec, "title": title, "policy": pack(k).ref, "k_min": pack(k).evaluate({}).outputs.get("k_min"),
            "sees_names": a["sees_names"], "as_of": k.clock.now_iso(), **result}


def _group_label(spec: dict[str, Any], value: Any) -> str:
    return org.label_of(spec["group_by"], value) if spec.get("group_by") else str(value)


def _working_on(k: Any, user: dict[str, Any], spec: dict[str, Any]) -> list[dict[str, Any]]:
    """Who worked here on the day asked about, or who works here now when no day is given."""
    day, everyone = spec["filters"].get("date_to"), people(k, user, spec["filters"])
    if not day or day >= k.clock.today():
        return [p for p in everyone if p["status"] == "active"]
    return [p for p in everyone if p["joined"] and p["joined"] <= day and (p["status"] == "active" or (p["left"] and p["left"] >= day))]


def _headcount(k: Any, user: dict[str, Any], spec: dict[str, Any]) -> dict[str, Any]:
    dim = spec["group_by"]
    active, day = _working_on(k, user, spec), spec["filters"].get("date_to")
    counts: dict[str, int] = defaultdict(int)
    for p in active:
        counts[p[dim]] += 1
    rows = [{"group": g, "label": _group_label(spec, g), "people": n} for g, n in sorted(counts.items(), key=lambda kv: -kv[1])]
    return {"columns": [["label", _dim_title(dim)], ["people", "People"]], "chart": "people", "rows": rows,
            "total": {"label": "Total", "people": len(active)}, "note": f"People employed on {date.fromisoformat(day):%-d %B %Y}, shown in the department, office and grade they have now." if day and day < k.clock.today()
            else "People currently employed (not counting joiners who haven't started)."}


def _movements(k: Any, user: dict[str, Any], spec: dict[str, Any]) -> dict[str, Any]:
    start, end = _period(k, spec["filters"])
    months: dict[str, dict[str, int]] = {}
    cursor = date.fromisoformat(start).replace(day=1)
    while cursor.isoformat() <= end:
        months[cursor.isoformat()[:7]] = {"joiners": 0, "leavers": 0}
        cursor = (cursor + timedelta(days=32)).replace(day=1)
    for p in people(k, user, spec["filters"]):
        if p["joined"] and start <= p["joined"] <= end and p["status"] != "pre_joining":
            months[p["joined"][:7]]["joiners"] += 1
        if p["left"] and start <= p["left"] <= end:
            months[p["left"][:7]]["leavers"] += 1
    rows = [{"group": m, "label": _month_label(m), **v} for m, v in months.items()]
    return {"columns": [["label", "Month"], ["joiners", "Joiners"], ["leavers", "Leavers"]], "chart": "joiners", "rows": rows,
            "total": {"label": "Total", "joiners": sum(r["joiners"] for r in rows), "leavers": sum(r["leavers"] for r in rows)},
            "note": f"From {start} to {end}."}


def _attrition(k: Any, user: dict[str, Any], spec: dict[str, Any]) -> dict[str, Any]:
    dim = spec["group_by"]
    start, end = _period(k, spec["filters"])
    groups: dict[str, dict[str, int]] = defaultdict(lambda: {"at_start": 0, "leavers": 0})
    for p in people(k, user, spec["filters"]):
        if p["joined"] and p["joined"] <= start and (not p["left"] or p["left"] >= start):
            groups[p[dim]]["at_start"] += 1
        if p["left"] and start <= p["left"] <= end:
            groups[p[dim]]["leavers"] += 1
    rows = []
    for g, v in sorted(groups.items(), key=lambda kv: str(kv[0])):
        shown = _show_number(k, "attrition", max(v["at_start"], v["leavers"]))
        pct = round(100 * v["leavers"] / v["at_start"], 1) if v["at_start"] else None
        rows.append({"group": g, "label": _group_label(spec, g), "suppressed": not shown,
                     "at_start": v["at_start"] if shown else TOO_FEW, "leavers": v["leavers"] if shown else TOO_FEW,
                     "attrition_pct": pct if shown else TOO_FEW})
    at_start = sum(v["at_start"] for v in groups.values())
    leavers = sum(v["leavers"] for v in groups.values())
    total_shown = _show_number(k, "attrition", max(at_start, leavers))
    total = {"label": "All", "at_start": at_start if total_shown else TOO_FEW, "leavers": leavers if total_shown else TOO_FEW,
             "attrition_pct": (round(100 * leavers / at_start, 1) if at_start else None) if total_shown else TOO_FEW}
    return {"columns": [["label", _dim_title(dim)], ["at_start", f"People on {start}"], ["leavers", "Left since"],
                        ["attrition_pct", "Attrition %"]],
            "chart": "attrition_pct", "rows": rows, "total": total,
            "note": f"Leavers between {start} and {end} as a share of the people employed on {start}. "
                    "Groups smaller than the minimum show \"too few to show\" and can't be opened."}


def _leave_bookings(k: Any) -> list[dict[str, Any]]:
    runs = k.store.query("SELECT r.id, r.subject, r.inputs, s.finished_at FROM workflow_runs r JOIN step_runs s "
                         "ON s.run_id=r.id AND s.step_id='book_leave' WHERE r.workflow='leave' AND s.status='done'")
    out = []
    for r in runs:
        inputs = loads(r["inputs"], {})
        out.append({"run_id": r["id"], "person_id": r["subject"], "leave_type": inputs.get("leave_type"),
                    "days": float(inputs.get("days") or 0), "start_date": inputs.get("start_date")})
    return out


def _leave_usage(k: Any, user: dict[str, Any], spec: dict[str, Any]) -> dict[str, Any]:
    dim = spec["group_by"]
    start, end = _period(k, spec["filters"], LEAVE_AHEAD_DAYS)
    in_view = {p["person_id"]: p for p in people(k, user, spec["filters"]) if p["status"] != "pre_joining"}
    group_people: dict[str, set] = defaultdict(set)
    for p in in_view.values():
        group_people[p[dim]].add(p["person_id"])
    days: dict[str, float] = defaultdict(float)
    takers: dict[str, set] = defaultdict(set)
    for b in _leave_bookings(k):
        p = in_view.get(b["person_id"])
        if p and b["start_date"] and start <= b["start_date"] <= end:
            days[p[dim]] += b["days"]
            takers[p[dim]].add(p["person_id"])
    rows = []
    for g in sorted(group_people, key=str):
        shown = _show_number(k, "leave_usage", len(group_people[g]))
        rows.append({"group": g, "label": _group_label(spec, g), "suppressed": not shown,
                     "people": len(group_people[g]),
                     "days": round(days[g], 1) if shown else TOO_FEW,
                     "days_per_person": round(days[g] / len(group_people[g]), 2) if shown else TOO_FEW})
    n = sum(len(s) for s in group_people.values())
    total_days = round(sum(days.values()), 1)
    total_shown = _show_number(k, "leave_usage", n)
    return {"columns": [["label", _dim_title(dim)], ["people", "People"], ["days", "Days of leave booked"],
                        ["days_per_person", "Days per person"]],
            "chart": "days", "rows": rows,
            "total": {"label": "All", "people": n, "days": total_days if total_shown else TOO_FEW,
                      "days_per_person": (round(total_days / n, 2) if n else 0) if total_shown else TOO_FEW},
            "note": f"Leave booked through HR Autopilot starting between {start} and {end}."}


def _exit_cases(k: Any) -> list[dict[str, Any]]:
    from apps.api.routes import _exit_v2_service as exit_svc   # the exit module's own view of its cases

    return exit_svc.list_cases(k)


FNF_WORDS = {"on_time": "On time", "breached": "Late", "amber": "Due soon", "not_started": "Before last day", "ended": "Stopped"}


def _fnf_outcome(c: dict[str, Any]) -> str:
    if c["fnf_done"]:
        return "signed_on_time" if c["fnf_status"] == "on_time" else "signed_late"
    return {"breached": "open_late", "amber": "open_due_soon"}.get(c["fnf_status"], "open_not_due" if not c["ended"] else "stopped")


FNF_OUTCOMES = {"signed_on_time": "Signed on time", "signed_late": "Signed late", "open_late": "Open and late",
                "open_due_soon": "Open, due soon", "open_not_due": "Open, not due yet", "stopped": "Stopped"}


def _fnf_rows(k: Any, user: dict[str, Any], spec: dict[str, Any]) -> list[dict[str, Any]]:
    start, end = _period(k, spec["filters"])
    in_view = {p["person_id"]: p for p in people(k, user, spec["filters"])}
    out = []
    for c in _exit_cases(k):
        p = in_view.get(c["person_id"])
        lwd = c.get("last_working_day")
        if p is None or (lwd and not start <= lwd <= end):
            continue
        out.append({**c, "_person": p, "_outcome": _fnf_outcome(c)})
    return out


def _exit_fnf(k: Any, user: dict[str, Any], spec: dict[str, Any]) -> dict[str, Any]:
    cases = _fnf_rows(k, user, spec)
    counts: dict[str, int] = defaultdict(int)
    for c in cases:
        counts[c["_outcome"]] += 1
    rows = [{"group": key, "label": label, "cases": counts[key]} for key, label in FNF_OUTCOMES.items()]
    signed = counts["signed_on_time"] + counts["signed_late"]
    from apps.api.routes import _exit_v2_service as exit_svc
    target = exit_svc.pack(k).tables["fnf_target_days"]["default"]
    return {"columns": [["label", "F&F"], ["cases", "Exits"]], "chart": "cases", "rows": rows,
            "total": {"label": "All exits", "cases": len(cases)},
            "headline": {"on_time_pct": round(100 * counts["signed_on_time"] / signed) if signed else None, "signed": signed,
                         "target_days": target},
            "note": f"Final settlement is due {target} days after the last working day (from the exit clearance policy)."}


def _onboarding_rows(k: Any, user: dict[str, Any], spec: dict[str, Any]) -> list[dict[str, Any]]:
    start, end = _period(k, spec["filters"])
    in_view = {p["person_id"]: p for p in people(k, user, spec["filters"])}
    runs = k.store.query("SELECT r.id, r.subject, r.created_at, s.finished_at FROM workflow_runs r JOIN step_runs s "
                         "ON s.run_id=r.id AND s.step_id='record_ready' WHERE r.workflow='onboarding' AND s.status='done'")
    out = []
    for r in runs:
        p = in_view.get(r["subject"])
        if p is None or not start <= r["finished_at"][:10] <= end:
            continue
        hours = (parse_ts(r["finished_at"]) - parse_ts(r["created_at"])).total_seconds() / 3600
        out.append({"run_id": r["id"], "_person": p, "started": r["created_at"], "ready": r["finished_at"],
                    "hours": round(hours, 1), "joining": p["joined"],
                    "ready_before_joining": bool(p["joined"] and r["finished_at"][:10] <= p["joined"])})
    return out


def _onboarding_time(k: Any, user: dict[str, Any], spec: dict[str, Any]) -> dict[str, Any]:
    dim = spec["group_by"]
    runs = _onboarding_rows(k, user, spec)
    groups: dict[str, list] = defaultdict(list)
    for r in runs:
        groups[r["_person"][dim]].append(r)
    rows = [{"group": g, "label": _group_label(spec, g), "joiners": len(rs),
             "avg_hours": round(sum(r["hours"] for r in rs) / len(rs), 1),
             "ready_before_joining": sum(1 for r in rs if r["ready_before_joining"])} for g, rs in sorted(groups.items(), key=lambda kv: str(kv[0]))]
    return {"columns": [["label", _dim_title(dim)], ["joiners", "Joiners"], ["avg_hours", "Average hours to all systems ready"],
                        ["ready_before_joining", "Ready before day one"]],
            "chart": "avg_hours", "rows": rows,
            "total": {"label": "All", "joiners": len(runs),
                      "avg_hours": round(sum(r["hours"] for r in runs) / len(runs), 1) if runs else None,
                      "ready_before_joining": sum(1 for r in runs if r["ready_before_joining"])},
            "note": "From the start of onboarding to the step that marks every system ready (laptop, access, accounts, payroll)."}


AGE_LABELS = {"under_a_day": "Under a day", "one_to_three_days": "1 to 3 days", "three_to_seven_days": "3 to 7 days",
              "over_a_week": "Over a week"}


def _approval_rows(k: Any, user: dict[str, Any]) -> list[dict[str, Any]]:
    now = k.clock.now()
    rules = pack(k)
    in_view = {p.get("id") for p in org.employees(k) if org.in_scope(p, user)}
    out = []
    for item in k.queue.list("open", limit=100000):
        subject = None
        if item.get("run_id"):
            subject = k.store.one("SELECT subject FROM workflow_runs WHERE id=?", (item["run_id"],))
            subject = subject and subject["subject"]
        everyone = "*" in (user.get("org_units") or [])
        if not everyone and subject not in in_view:      # a department head sees only their own people's items
            continue
        hours = (now - parse_ts(item["created_at"])).total_seconds() / 3600
        bucket = rules.evaluate({"age_hours": hours}).outputs["age_bucket"]
        out.append({"item": item, "hours": round(hours, 1), "bucket": bucket})
    return out


def _open_approvals(k: Any, user: dict[str, Any], spec: dict[str, Any]) -> dict[str, Any]:
    items = _approval_rows(k, user)
    counts: dict[str, int] = defaultdict(int)
    for i in items:
        counts[i["bucket"]] += 1
    rows = [{"group": b, "label": label, "waiting": counts[b]} for b, label in AGE_LABELS.items()]
    return {"columns": [["label", "Waiting for"], ["waiting", "Open items"]], "chart": "waiting", "rows": rows,
            "total": {"label": "All open", "waiting": len(items)},
            "note": "Every decision or task waiting for a person, by how long it has waited."}


def _automation_cost(k: Any, user: dict[str, Any], spec: dict[str, Any]) -> dict[str, Any]:
    wf = metrics.overview(k)["workflows"]
    spent = {r["workflow"]: r["c"] for r in k.store.query("SELECT workflow, COALESCE(SUM(cost_inr),0) AS c FROM workflow_runs GROUP BY workflow")}
    rows = []
    for name, m in sorted(wf.items(), key=lambda kv: -kv[1]["runs"]):
        if not m["runs"]:
            continue
        rows.append({"group": name, "label": name.replace("_", " ").capitalize(), "about": m["description"], "runs": m["runs"],
                     "automation_pct": round(100 * m["automation_rate"], 1) if m["automation_rate"] is not None else None,
                     "cost_per_run_inr": round(m["cost_mean"], 4) if m["cost_mean"] is not None else None,
                     "total_cost_inr": round(spent.get(name, 0.0), 4)})
    return {"columns": [["label", "Process"], ["runs", "Runs"], ["automation_pct", "Steps done without a person %"],
                        ["cost_per_run_inr", "₹ per completed run"], ["total_cost_inr", "₹ spent"]],
            "chart": "automation_pct", "rows": rows,
            "total": {"label": "All", "runs": sum(r["runs"] for r in rows), "total_cost_inr": round(sum(r["total_cost_inr"] for r in rows), 4)},
            "note": "Measured from workflow runs (the same numbers as the Overview page)."}


def _service_rows(k: Any, user: dict[str, Any], spec: dict[str, Any]) -> list[dict[str, Any]]:
    today, rules = date.fromisoformat(k.clock.today()), pack(k)
    return [{**p, "band": rules.evaluate({"years": (today - date.fromisoformat(p["joined"])).days / 365.25}).outputs["service_band"]}
            for p in people(k, user, spec["filters"]) if p["status"] == "active" and p["joined"]]


def _length_of_service(k: Any, user: dict[str, Any], spec: dict[str, Any]) -> dict[str, Any]:
    bands = [p["band"] for p in _service_rows(k, user, spec)]
    rows = [{"group": b, "label": label, "people": bands.count(b)} for b, label in pack(k).tables["service_labels"].items()]
    return {"columns": [["label", "Time here"], ["people", "People"]], "chart": "people", "rows": rows,
            "total": {"label": "Total", "people": len(bands)}, "note": "Counted from the joining date to today."}


def _ticket_rows(k: Any, user: dict[str, Any], spec: dict[str, Any]) -> list[dict[str, Any]]:
    """Tickets raised by people in view. Never the words of one: those are between the person and the team."""
    tickets._ready(k)
    seen = {p["person_id"] for p in people(k, user, spec["filters"])}
    raised_by = {u["id"] for u in k.users() if u.get("person_id") in seen}
    return [tickets._view(k, r) for r in k.store.query("SELECT * FROM tickets ORDER BY created_at DESC, id") if r["user_id"] in raised_by]


def _by_topic(rows: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    topics: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for t in rows:
        topics[t["topic"]].append(t)
    return topics


def _helpdesk(k: Any, user: dict[str, Any], spec: dict[str, Any]) -> dict[str, Any]:
    topics = _by_topic(_ticket_rows(k, user, spec))
    rows = [{"group": t, "label": ts[0]["topic_label"], "tickets": len(ts), "open": sum(x["state"] != "closed" for x in ts)} for t, ts in sorted(topics.items(), key=lambda kv: -len(kv[1]))]
    return {"columns": [["label", "Topic"], ["tickets", "Tickets"], ["open", "Still open"]], "chart": "tickets", "rows": rows,
            "total": {"label": "All", "tickets": sum(r["tickets"] for r in rows), "open": sum(r["open"] for r in rows)}, "note": "Every ticket raised so far."}


def _helpdesk_in_time(k: Any, user: dict[str, Any], spec: dict[str, Any]) -> dict[str, Any]:
    closed = [t for t in _ticket_rows(k, user, spec) if t["state"] == "closed"]

    def line(ts: list[dict[str, Any]]) -> dict[str, Any]:
        scores = [t["score"] for t in ts if t["score"]]
        return {"closed": len(ts), "in_time_pct": round(100 * sum(not t["late"] for t in ts) / len(ts), 1) if ts else None, "score": round(sum(scores) / len(scores), 1) if scores else None}
    return {"columns": [["label", "Topic"], ["closed", "Closed"], ["in_time_pct", "Closed within the target %"], ["score", "Average score out of 5"]], "chart": "in_time_pct",
            "rows": [{"group": t, "label": ts[0]["topic_label"], **line(ts)} for t, ts in _by_topic(closed).items()], "total": {"label": "All", **line(closed)},
            "note": "Closed tickets only, against the target for their topic."}


def _thanks_rows(k: Any, user: dict[str, Any], spec: dict[str, Any]) -> list[dict[str, Any]]:
    together._ready(k)
    seen = {p["person_id"]: p for p in people(k, user, spec["filters"])}
    return [seen[r["to_person"]] for r in k.store.query("SELECT to_person FROM feed_posts WHERE kind='thanks' AND removed=0 ORDER BY at DESC") if r["to_person"] in seen]


def _thanks(k: Any, user: dict[str, Any], spec: dict[str, Any]) -> dict[str, Any]:
    dim, given = spec["group_by"], _thanks_rows(k, user, spec)
    size: dict[str, int] = defaultdict(int)
    for p in people(k, user, spec["filters"]):
        size[p[dim]] += p["status"] == "active"
    rows = []
    for g, n in sorted(size.items(), key=lambda kv: str(kv[0])):
        shown = _show_number(k, "thanks", n)
        rows.append({"group": g, "label": _group_label(spec, g), "suppressed": not shown, "thanks": sum(t[dim] == g for t in given) if shown else TOO_FEW})
    hidden = any(r["suppressed"] for r in rows)        # a total beside one hidden group would give it away
    return {"columns": [["label", _dim_title(dim)], ["thanks", "Thanks"]], "chart": "thanks", "rows": rows,
            "total": {"label": "All", "thanks": TOO_FEW if hidden else len(given)}, "note": "Public thanks in the company feed, by who received them."}


def _hiring_stages(k: Any, user: dict[str, Any], spec: dict[str, Any]) -> dict[str, Any]:
    boards = [recruitment.pipeline(k, j["id"]) for j in _jobs(k)]
    counts: dict[str, int] = defaultdict(int)
    for board in boards:
        for column in board["columns"]:
            counts[column["label"]] += len(column["cards"])
    rows = [{"group": label, "label": label, "people": n} for label, n in counts.items() if n]
    return {"columns": [["label", "Stage"], ["people", "Applicants"]], "chart": "people", "rows": rows,
            "total": {"label": "Total", "people": sum(counts.values())}, "note": "Everyone who applied to a job that has been published."}


def _jobs(k: Any) -> list[dict[str, Any]]:
    recruitment.ensure_tables(k)
    return k.store.query("SELECT DISTINCT job_id AS id FROM recruitment_applications WHERE run_id IS NOT NULL ORDER BY job_id")


def _applicants(k: Any, user: dict[str, Any], spec: dict[str, Any]) -> dict[str, Any]:
    boards = [recruitment.pipeline(k, j["id"]) for j in _jobs(k)]
    rows = sorted(({"group": b["job"]["job_id"], "label": b["job"]["title"], "people": b["total"]} for b in boards), key=lambda r: -r["people"])
    return {"columns": [["label", "Job"], ["people", "Applicants"]], "chart": "people", "rows": rows,
            "total": {"label": "Total", "people": sum(r["people"] for r in rows)}, "note": "All applications so far, whatever happened next."}


def _signed_pay(k: Any, user: dict[str, Any], spec: dict[str, Any]) -> list[tuple[str, list[dict[str, Any]]]]:
    """Months Finance has signed, newest first, with the pay lines of the people this reader may see."""
    seen = {p["person_id"]: p for p in people(k, user, spec["filters"])}
    return [(r["month"], [{**seen[line["person_id"]], **line} for line in r["lines"] if line["person_id"] in seen]) for r in payroll.runs(k) if r["state"] == "signed"]


def _by_group(k: Any, user: dict[str, Any], spec: dict[str, Any], field: str, title: str, unit: str) -> dict[str, Any]:
    signed, dim = _signed_pay(k, user, spec), spec["group_by"]
    month, lines = signed[0] if signed else (None, [])
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for line in lines:
        groups[line[dim]].append(line)
    rows = [{"group": g, "label": _group_label(spec, g), "people": len(ls), field: round(sum(line[field] for line in ls), 1)} if _show_number(k, spec["report"], len(ls))
            else {"group": g, "label": _group_label(spec, g), "people": None, field: TOO_FEW, "suppressed": True} for g, ls in groups.items()]
    hidden = any(r.get("suppressed") for r in rows)       # a total beside one hidden group would give that group away
    return {"columns": [["label", _dim_title(dim)], ["people", "People"], [field, title]], "chart": field,
            "rows": sorted(rows, key=lambda r: (bool(r.get("suppressed")), -(r[field] if not r.get("suppressed") else 0))),
            "total": None if hidden else {"label": "Total", "people": len(lines), field: round(sum(line[field] for line in lines), 1)},
            "note": f"{unit} {_month_label(month)}, as signed by Finance." if month else "No month has been signed yet."}


def _pay_cost(k: Any, user: dict[str, Any], spec: dict[str, Any]) -> dict[str, Any]:
    return _by_group(k, user, spec, "gross", "Pay before deductions (₹)", "Pay for")


def _unpaid_days(k: Any, user: dict[str, Any], spec: dict[str, Any]) -> dict[str, Any]:
    return _by_group(k, user, spec, "unpaid_days", "Unpaid days", "Days nobody was paid for in")


def _pay_months(k: Any, user: dict[str, Any], spec: dict[str, Any]) -> dict[str, Any]:
    rows = [{"group": month, "label": _month_label(month), "people": len(lines), "gross": round(sum(x["gross"] for x in lines)), "net": round(sum(x["net"] for x in lines))}
            for month, lines in reversed(_signed_pay(k, user, spec)) if _show_number(k, "pay_cost", len(lines))]
    return {"columns": [["label", "Month"], ["people", "People"], ["gross", "Before deductions (₹)"], ["net", "Take-home (₹)"]], "chart": "gross", "rows": rows,
            "total": None, "note": "Months signed by Finance." if rows else "No month to show yet."}


DAY_WORDS = {"present": "Full day", "half_day": "Half day", "absent": "Nothing recorded", "incomplete": "Forgot to check out", "leave": "On leave"}


def _attendance(k: Any, user: dict[str, Any], spec: dict[str, Any]) -> list[tuple[dict[str, Any], list[dict[str, Any]]]]:
    """Each person with attendance on record, and their finished working days in the last thirty."""
    on_record = {r["person_id"] for r in k.store.query("SELECT DISTINCT person_id FROM lifecycle_events WHERE event LIKE 'attendance.%'")}
    return [(p, [d for d in attendance.recent_days(k, p["person_id"]) if d["status"] in DAY_WORDS])
            for p in people(k, user, spec["filters"]) if p["status"] == "active" and p["person_id"] in on_record]


def _attendance_days(k: Any, user: dict[str, Any], spec: dict[str, Any]) -> dict[str, Any]:
    everyone = _attendance(k, user, spec)
    columns = [["label", "Kind of day"], ["days", "Days"]]
    if not _show_number(k, "attendance_hours", len(everyone)):
        return {"columns": columns, "chart": "days", "rows": [], "total": None, "note": "Too few people have attendance on record to show."}
    counts: dict[str, int] = defaultdict(int)
    for _, days in everyone:
        for d in days:
            counts[d["status"]] += 1
    rows = [{"group": s, "label": word, "days": counts[s]} for s, word in DAY_WORDS.items() if counts[s]]
    return {"columns": columns, "chart": "days", "rows": rows, "total": {"label": "Total", "days": sum(counts.values())},
            "note": f"Finished working days of the {len(everyone)} people with attendance on record."}


def _averages(k: Any, spec: dict[str, Any], groups: dict[str, list[dict[str, Any]]], columns: list[list[str]], note: str) -> dict[str, Any]:
    """One row for each group of people, averaged over the people in it. Small groups show no figure."""
    fields, rows = [c[0] for c in columns], []
    for group, members in groups.items():
        shown = _show_number(k, spec["report"], len(members))
        figures = {f: round(sum(m[f] for m in members) / len(members), 1) if shown else TOO_FEW for f in fields}
        rows.append({"group": group, "label": _group_label(spec, group), "people": len(members) if shown else None, **figures, **({} if shown else {"suppressed": True})})
    rows.sort(key=lambda r: (bool(r.get("suppressed")), str(r["label"])))
    return {"columns": [["label", _dim_title(spec["group_by"])], ["people", "People"], *columns], "chart": fields[0], "rows": rows, "total": None, "note": note}


def _attendance_hours(k: Any, user: dict[str, Any], spec: dict[str, Any]) -> dict[str, Any]:
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for p, days in _attendance(k, user, spec):
        worked = [d for d in days if d["worked_minutes"]]
        if worked:
            groups[p[spec["group_by"]]].append({"hours": sum(d["worked_minutes"] for d in worked) / len(worked) / 60,
                                                "late_pct": 100 * sum(d["late_minutes"] > 0 for d in worked) / len(worked)})
    return _averages(k, spec, groups, [["hours", "Hours a day"], ["late_pct", "Late arrivals (%)"]],
                     "Averages over the last thirty days, for people with attendance on record.")


def _review_stages(k: Any, user: dict[str, Any], spec: dict[str, Any]) -> dict[str, Any]:
    in_view = {p["person_id"] for p in people(k, user, spec["filters"])}
    counts: dict[str, int] = defaultdict(int)
    for person_id, run in performance._latest_runs(k, performance.REVIEW).items():
        if person_id in in_view:
            counts[performance._review_row(k, run, {})["stage"]] += 1
    rows = [{"group": s, "label": s, "people": n} for s, n in sorted(counts.items(), key=lambda kv: -kv[1])]
    return {"columns": [["label", "Stage"], ["people", "Reviews"]], "chart": "people", "rows": rows,
            "total": {"label": "Total", "people": sum(counts.values())}, "note": "Where each review is now. Ratings are never shown here."}


def _goal_progress(k: Any, user: dict[str, Any], spec: dict[str, Any]) -> dict[str, Any]:
    agreed, rules = goal_progress._agreed(k), goal_progress._pack(k)
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for p in people(k, user, spec["filters"]):
        if p["person_id"] in agreed:
            groups[p[spec["group_by"]]].append({"percent": goal_progress._plan(k, p["person_id"], agreed[p["person_id"]], rules)["achievement"]})
    return _averages(k, spec, groups, [["percent", "Done (%)"]], "For people whose goals are agreed. Each goal counts by its weight.")


REPORTS = {"headcount": _headcount, "movements": _movements, "attrition": _attrition, "leave_usage": _leave_usage,
           "exit_fnf": _exit_fnf, "onboarding_time": _onboarding_time, "open_approvals": _open_approvals,
           "automation_cost": _automation_cost, "length_of_service": _length_of_service, "helpdesk": _helpdesk,
           "helpdesk_in_time": _helpdesk_in_time, "thanks": _thanks, "hiring_stages": _hiring_stages, "applicants": _applicants,
           "pay_cost": _pay_cost, "pay_months": _pay_months, "unpaid_days": _unpaid_days,
           "attendance_days": _attendance_days, "attendance_hours": _attendance_hours, "review_stages": _review_stages, "goal_progress": _goal_progress}


def _dim_title(dim: str | None) -> str:
    return {"department": "Department", "location": "Location", "grade": "Grade"}.get(dim or "", "Group")


def _month_label(month: str) -> str:
    return date.fromisoformat(month + "-01").strftime("%b %Y")


# ── drill down: the rows behind a number ────────────────────────────────────────

def drill(k: Any, user: dict[str, Any], raw_spec: Any, group: str | None) -> dict[str, Any]:
    """The rows behind one row of a report (or all rows when group is None). Names only for HR roles;
    a suppressed group cannot be opened at all."""
    report = run(k, user, raw_spec)
    spec = report["spec"]
    if group is not None:
        match = next((r for r in report["rows"] if str(r["group"]) == group), None)
        if match is None:
            raise ReportError("That row isn't in this report.", 404)
        if match.get("suppressed"):
            raise ReportError("This group is too small to show who is in it (small-group rule RP-003 in "
                              f"{report['policy']}).", 403, {"rule": "RP-003", "pack": report["policy"]})
    elif any(r.get("suppressed") for r in report["rows"]):
        raise ReportError("Some groups in this report are too small to list; open one group at a time.", 403,
                          {"rule": "RP-003", "pack": report["policy"]})
    columns, rows = DRILLS[spec["report"]](k, user, spec, group)
    if not report["sees_names"]:
        masked = set(pack(k).tables["masked_columns"]["columns"])
        columns = [c for c in columns if c[0] not in masked]
        rows = [{key: v for key, v in r.items() if key not in masked} for r in rows]
    return {"spec": spec, "title": report["title"], "group": group,
            "group_label": next((r["label"] for r in report["rows"] if str(r["group"]) == group), "All") if group else "All",
            "columns": columns, "rows": rows, "names_hidden": not report["sees_names"], "policy": report["policy"]}


PERSON_COLUMNS = [["name", "Name"], ["department", "Department"], ["location", "Location"], ["grade", "Grade"]]


def _person_cells(p: dict[str, Any]) -> dict[str, Any]:
    return {"name": p["name"], "department": org.label_of("department", p["department"]),
            "location": org.label_of("location", p["location"]), "grade": p["grade"]}


def _in_group(spec: dict[str, Any], p: dict[str, Any], group: str | None) -> bool:
    return group is None or str(p[spec["group_by"]]) == group


def _drill_headcount(k, user, spec, group):
    rows = [{**_person_cells(p), "joined": p["joined"]} for p in _working_on(k, user, spec)
            if _in_group(spec, p, group)]
    return PERSON_COLUMNS + [["joined", "Joined"]], sorted(rows, key=lambda r: (r["department"], r["name"]))


def _drill_movements(k, user, spec, group):
    start, end = _period(k, spec["filters"])
    rows = []
    for p in people(k, user, spec["filters"]):
        if p["joined"] and start <= p["joined"] <= end and p["status"] != "pre_joining" and (group is None or p["joined"][:7] == group):
            rows.append({**_person_cells(p), "event": "Joined", "date": p["joined"]})
        if p["left"] and start <= p["left"] <= end and (group is None or p["left"][:7] == group):
            rows.append({**_person_cells(p), "event": "Left", "date": p["left"]})
    return PERSON_COLUMNS + [["event", "What happened"], ["date", "Date"]], sorted(rows, key=lambda r: r["date"])


def _drill_attrition(k, user, spec, group):
    start, end = _period(k, spec["filters"])
    rows = [{**_person_cells(p), "joined": p["joined"], "left": p["left"]} for p in people(k, user, spec["filters"])
            if p["left"] and start <= p["left"] <= end and _in_group(spec, p, group)]
    return PERSON_COLUMNS + [["joined", "Joined"], ["left", "Left"]], sorted(rows, key=lambda r: r["left"])


def _drill_leave(k, user, spec, group):
    start, end = _period(k, spec["filters"], LEAVE_AHEAD_DAYS)
    in_view = {p["person_id"]: p for p in people(k, user, spec["filters"])}
    rows = []
    for b in _leave_bookings(k):
        p = in_view.get(b["person_id"])
        if p and b["start_date"] and start <= b["start_date"] <= end and _in_group(spec, p, group):
            rows.append({**_person_cells(p), "leave_type": (b["leave_type"] or "").capitalize(), "days": b["days"], "from": b["start_date"]})
    return PERSON_COLUMNS + [["leave_type", "Leave"], ["days", "Days"], ["from", "From"]], sorted(rows, key=lambda r: r["from"])


def _drill_fnf(k, user, spec, group):
    rows = [{**_person_cells(c["_person"]), "outcome": FNF_OUTCOMES[c["_outcome"]], "last_working_day": c["last_working_day"],
             "fnf_due_on": c["fnf_due_on"], "fnf_signed_on": c["fnf_signed_on"], "stage": c["stage"]}
            for c in _fnf_rows(k, user, spec) if group is None or c["_outcome"] == group]
    return PERSON_COLUMNS + [["outcome", "F&F"], ["last_working_day", "Last day"], ["fnf_due_on", "Due"],
                             ["fnf_signed_on", "Signed"], ["stage", "Where it is"]], rows


def _drill_onboarding(k, user, spec, group):
    rows = [{**_person_cells(r["_person"]), "started": r["started"][:16].replace("T", " "), "ready": r["ready"][:16].replace("T", " "),
             "hours": r["hours"], "joining": r["joining"]}
            for r in _onboarding_rows(k, user, spec) if _in_group(spec, r["_person"], group)]
    return PERSON_COLUMNS + [["started", "Started"], ["ready", "All systems ready"], ["hours", "Hours"], ["joining", "Joining date"]], rows


def _drill_approvals(k, user, spec, group):
    rows = [{"title": i["item"]["title"], "waiting_for": ", ".join(role_label(r) for r in i["item"]["approver_roles"]),
             "since": i["item"]["created_at"][:16].replace("T", " "), "hours": i["hours"], "age": AGE_LABELS[i["bucket"]]}
            for i in _approval_rows(k, user) if group is None or i["bucket"] == group]
    return [["title", "What"], ["waiting_for", "Waiting for"], ["since", "Since"], ["hours", "Hours waiting"], ["age", "Age"]], \
        sorted(rows, key=lambda r: -r["hours"])


def _drill_automation(k, user, spec, group):
    where, params = ("WHERE workflow=?", (group,)) if group else ("", ())
    runs = k.store.query(f"SELECT id, workflow, status, cost_inr, created_at FROM workflow_runs {where} ORDER BY created_at DESC LIMIT 500", params)
    human = {r["run_id"]: r["n"] for r in k.store.query("SELECT run_id, SUM(human_touch) AS n FROM step_runs GROUP BY run_id")}
    rows = [{"process": r["workflow"], "status": r["status"], "started": r["created_at"][:16].replace("T", " "),
             "steps_by_a_person": human.get(r["id"]) or 0, "cost_inr": round(r["cost_inr"], 5)} for r in runs]
    return [["process", "Process"], ["status", "Status"], ["started", "Started"], ["steps_by_a_person", "Steps a person did"],
            ["cost_inr", "₹"]], rows


def _drill_service(k, user, spec, group):
    rows = [{**_person_cells(p), "joined": p["joined"]} for p in _service_rows(k, user, spec) if group is None or p["band"] == group]
    return PERSON_COLUMNS + [["joined", "Joined"]], sorted(rows, key=lambda r: r["joined"])


def _drill_helpdesk(k, user, spec, group):
    closed_only = spec["report"] == "helpdesk_in_time"
    rows = [{"ticket": t["id"], "topic": t["topic_label"], "raised": t["created_at"][:10], "state": t["state"], "in_time": "No" if t["late"] else "Yes"}
            for t in _ticket_rows(k, user, spec) if (group is None or t["topic"] == group) and (t["state"] == "closed" or not closed_only)]
    return [["ticket", "Ticket"], ["topic", "Topic"], ["raised", "Raised"], ["state", "State"], ["in_time", "Within target"]], rows


def _drill_thanks(k, user, spec, group):
    # A list of who was thanked could be used to judge people, so this report stops at the group.
    raise ReportError("Thanks are counted by group only. Who was thanked stays in the company feed.", 403)


PAGE_OF = {"hiring_stages": "Hiring pipeline", "applicants": "Hiring pipeline", "attendance_days": "Attendance", "attendance_hours": "Attendance",
           "review_stages": "Performance", "goal_progress": "Goals"}


def _drill_on_its_page(k, user, spec, group):
    page = PAGE_OF.get(spec["report"], "Pay")
    raise ReportError(f"This report shows totals. The people behind them are on the {page} page, for those who may see them there.", 403)


DRILLS = {"headcount": _drill_headcount, "movements": _drill_movements, "attrition": _drill_attrition, "leave_usage": _drill_leave,
          "exit_fnf": _drill_fnf, "onboarding_time": _drill_onboarding, "open_approvals": _drill_approvals,
          "automation_cost": _drill_automation, "length_of_service": _drill_service, "helpdesk": _drill_helpdesk,
          "helpdesk_in_time": _drill_helpdesk, "thanks": _drill_thanks, **{r: _drill_on_its_page for r in
          ("hiring_stages", "applicants", "pay_cost", "pay_months", "unpaid_days", "attendance_days", "attendance_hours", "review_stages", "goal_progress")}}


# ── CSV ─────────────────────────────────────────────────────────────────────────

def to_csv(columns: list[list[str]], rows: list[dict[str, Any]], total: dict[str, Any] | None = None) -> str:
    """The same columns and values as the screen. A cell never starts a spreadsheet formula."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([title for _, title in columns])
    for r in rows + ([total] if total else []):
        writer.writerow([_cell(r.get(key)) for key, _ in columns])
    return buf.getvalue()


def _cell(value: Any) -> str:
    text = "" if value is None else str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@") else text


# ── saved reports (per user) ────────────────────────────────────────────────────

def _ensure(k: Any) -> None:
    with k.store.tx() as conn:
        conn.execute(SCHEMA)


def saved(k: Any, user: dict[str, Any]) -> list[dict[str, Any]]:
    _ensure(k)
    rows = k.store.query("SELECT * FROM reports_saved WHERE user_id=? ORDER BY created_at, id", (user["id"],))
    return [{**r, "spec": loads(r["spec"], {})} for r in rows]


def _log(k: Any, user: dict[str, Any], did: str, saved_id: str) -> None:
    k.audit.append(AuditEntry(actor=k.principal(user["id"]).label, action=f"report.{did}", kind="step", outcome="ok",
                              policy_versions=[pack(k).ref], inputs={"saved": saved_id}))


def save(k: Any, user: dict[str, Any], name: str, raw_spec: Any) -> dict[str, Any]:
    require_view(k, user)
    spec, problems = check_spec(raw_spec, allowed(k, user))
    if spec is None:
        raise ReportError("Can't save a spec that isn't allowed: " + "; ".join(problems), 422)
    name = (name or "").strip()[:80] or pack(k).tables["reports"][spec["report"]]["title"]
    _ensure(k)
    existing = k.store.one("SELECT * FROM reports_saved WHERE user_id=? AND name=?", (user["id"], name))
    if existing:                                                      # saving twice under one name updates it
        with k.store.tx() as conn:
            conn.execute("UPDATE reports_saved SET spec=? WHERE id=?", (dumps(spec), existing["id"]))
        _log(k, user, "changed", existing["id"])
        return {**existing, "spec": spec}
    row = {"id": new_id("RPT"), "user_id": user["id"], "name": name, "spec": spec, "created_at": k.clock.now_iso()}
    with k.store.tx() as conn:
        conn.execute("INSERT INTO reports_saved (id, user_id, name, spec, created_at) VALUES (?,?,?,?,?)",
                     (row["id"], row["user_id"], row["name"], dumps(spec), row["created_at"]))
    _log(k, user, "saved", row["id"])
    return row


def delete_saved(k: Any, user: dict[str, Any], saved_id: str) -> dict[str, Any]:
    _ensure(k)
    with k.store.tx() as conn:
        n = conn.execute("DELETE FROM reports_saved WHERE id=? AND user_id=?", (saved_id, user["id"])).rowcount
    if n:
        _log(k, user, "removed", saved_id)
    return {"deleted": bool(n)}


# ── ask a question ──────────────────────────────────────────────────────────────

def ask(k: Any, user: dict[str, Any], question: str) -> dict[str, Any]:
    """The small model proposes a spec (workflow report_query); code checks it; nothing runs yet."""
    require_view(k, user)
    question = (question or "").strip()[:300]
    if not question:
        raise ReportError("Type a question first.", 422)
    allow = allowed(k, user)
    run_id = k.orchestrator.start("report_query", subject_id=None, principal=k.principal(user["id"]),
                                  inputs={"question": question, "allowed": allow})
    run_row = k.orchestrator.run(run_id)
    step = k.orchestrator.steps(run_id)["interpret"]
    if step["status"] != "done":
        reason = "Automatic answers are paused by a safety switch." if step["status"] == "paused" else \
            "The AI couldn't turn that into a report."
        return {"run_id": run_id, "accepted": False, "spec": None, "problems": [reason + " Pick the report and filters yourself below."],
                "explanation": "", "cost_inr": run_row["cost_inr"], "tier": step["tier"]}
    out = step["outputs"] or {}
    # Checked again here, against the allow-list as it is now: the API never runs an unchecked spec.
    spec, problems = check_spec(out.get("proposed"), allow)
    return {"run_id": run_id, "question": question, "accepted": spec is not None, "spec": spec, "problems": problems,
            "proposed": out.get("proposed"), "explanation": out.get("explanation"), "confidence": out.get("confidence"),
            "cost_inr": run_row["cost_inr"], "tier": step["tier"]}
