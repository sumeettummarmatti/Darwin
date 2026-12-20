"""Dashboards: charts a person puts together from the standard reports, shares, and has sent to colleagues regularly.

* Every chart is worked out with the reader's own access. Sharing or sending a dashboard never shows anyone a
  department, a small group or a name they could not already see in Reports.
* A dashboard keeps questions (report specs), never numbers. Only what was sent keeps its numbers, as a dated copy.
* Sending happens in the background (apps/api/background.py), once per person and day. After a long gap only the
  latest one is sent.
"""
from __future__ import annotations

import threading
from datetime import date, timedelta
from typing import Any

from apps.api.routes import _reports_service as reports
from core.audit import AuditEntry
from core.db import dumps, loads
from skills.report_query.spec_check import check_spec

SCHEMA = ("""CREATE TABLE IF NOT EXISTS dashboards (id TEXT PRIMARY KEY, user_id TEXT NOT NULL, by_name TEXT NOT NULL, name TEXT NOT NULL, charts TEXT NOT NULL,
             shared INTEGER NOT NULL DEFAULT 0, removed INTEGER NOT NULL DEFAULT 0, UNIQUE (user_id, name))""",
          """CREATE TABLE IF NOT EXISTS dashboard_sends (dashboard_id TEXT PRIMARY KEY, every TEXT NOT NULL, day INTEGER NOT NULL, people TEXT NOT NULL, next_on TEXT NOT NULL)""",
          """CREATE TABLE IF NOT EXISTS dashboard_copies (dashboard_id TEXT NOT NULL, user_id TEXT NOT NULL, due_on TEXT NOT NULL, name TEXT NOT NULL, by_name TEXT NOT NULL,
             charts TEXT NOT NULL, at TEXT NOT NULL, PRIMARY KEY (dashboard_id, user_id, due_on))""")
_lock = threading.Lock()
Refused = reports.ReportError


def _pack(k: Any) -> Any:
    return k.registry.pack("dashboards", k.clock.today())


def _ready(k: Any, user: dict[str, Any] | None = None) -> None:
    if user:
        reports.require_view(k, user)
    with k.store.tx() as conn:
        for statement in SCHEMA:
            conn.execute(statement)


def _check(k: Any, user: dict[str, Any], **facts: Any) -> None:
    ruled = k.pdp.evaluate("dashboards", facts, actor=f"human:{user['id']}")
    if not ruled.ok:
        raise Refused(f"{ruled.error[0].upper()}{ruled.error[1:]} (rule {ruled.error_rule}).", 422)


def _log(k: Any, actor: str, move: str, dashboard_id: str, **more: Any) -> None:
    k.audit.append(AuditEntry(actor=actor, action=f"dashboard.{move}", kind="step", outcome="ok", policy_versions=[_pack(k).ref], inputs={"dashboard": dashboard_id, **more}))


def _chart(k: Any, user: dict[str, Any], spec: dict[str, Any]) -> dict[str, Any]:
    """One chart as this reader may see it. A chart outside their access says so instead of showing a number."""
    try:
        result = reports.run(k, user, spec)
    except Refused:
        return {"title": _pack_title(k, spec), "bars": [], "note": "This chart covers people or departments you do not look after."}
    key = result["chart"]
    group = spec.get("group_by")
    return {"title": result["title"] + (f" by {group}" if group else ""), "unit": "%" if key.endswith("_pct") else "", "note": result["note"],
            "measure": dict(map(tuple, result["columns"])).get(key, ""),
            "bars": [{"label": r["label"], "value": r.get(key) if isinstance(r.get(key), (int, float)) else None} for r in result["rows"]]}


def _pack_title(k: Any, spec: dict[str, Any]) -> str:
    return (reports.pack(k).tables["reports"].get(spec.get("report")) or {"title": "A report"})["title"]


def _readers(k: Any) -> list[dict[str, Any]]:
    """Everyone who may open reports, so the only people one can be sent to."""
    return [u for u in k.users() if reports.access(k, u)["may_view"]]


def _next(today: date, every: str, day: int) -> date:
    """The next day it is due, after today."""
    if every == "week":
        return today + timedelta(days=(day - today.isoweekday() - 1) % 7 + 1)
    this_month = today.replace(day=day)
    return this_month if this_month > today else (today.replace(day=28) + timedelta(days=4)).replace(day=day)


def _last_due(first: date, every: str, day: int, today: date) -> date:
    while (after := _next(first, every, day)) <= today:
        first = after
    return first


def send_due(k: Any) -> int:
    """Make the dated copies that are due. Each reader's copy is worked out with that reader's access."""
    _ready(k)
    today, made = date.fromisoformat(k.clock.today()), 0
    with _lock:
        for row in k.store.query("""SELECT s.*, d.name, d.by_name, d.charts FROM dashboard_sends s JOIN dashboards d ON d.id=s.dashboard_id
                                    WHERE d.removed=0 AND s.next_on<=?""", (today.isoformat(),)):
            due = _last_due(date.fromisoformat(row["next_on"]), row["every"], row["day"], today)
            readers = {u["id"]: u for u in _readers(k)}                     # somebody who lost access gets nothing
            copies = [(u, [_chart(k, readers[u], s) for s in loads(row["charts"], [])]) for u in loads(row["people"], []) if u in readers]
            with k.store.tx() as conn:
                for user_id, charts in copies:
                    made += conn.execute("INSERT OR IGNORE INTO dashboard_copies VALUES (?,?,?,?,?,?,?)",
                                         (row["dashboard_id"], user_id, due.isoformat(), row["name"], row["by_name"], dumps(charts), k.clock.now_iso())).rowcount
                conn.execute("UPDATE dashboard_sends SET next_on=? WHERE dashboard_id=?", (_next(today, row["every"], row["day"]).isoformat(), row["dashboard_id"]))
            _log(k, "system", "sent", row["dashboard_id"], due_on=due.isoformat(), people=len(copies))
    return made


def _ready_made(k: Any, user: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """The dashboards that come with the product, by the id that opens them."""
    return {f"ready:{i}": {**r, "specs": [{"report": report, "group_by": by, "filters": {}} for report, by in r["charts"]]} for i, r in _pack(k).tables["ready_made"].items()
            if any(reports.may_open(k, user, report) for report, _ in r["charts"])}


def page(k: Any, user: dict[str, Any], open_id: str | None = None) -> dict[str, Any]:
    _ready(k, user)
    send_due(k)
    rows = k.store.query("SELECT * FROM dashboards WHERE removed=0 AND (user_id=? OR shared=1) ORDER BY user_id!=?, name", (user["id"], user["id"]))
    row = next((r for r in rows if r["id"] == open_id), rows[0] if rows else None)
    tables, shown = _pack(k).tables, None
    ready = _ready_made(k, user)
    if open_id in ready:
        one = ready[open_id]
        shown = {"id": open_id, "name": one["title"], "by_name": "", "ready_made": True, "mine": False, "shared": False, "send": None, "specs": one["specs"],
                 "charts": [_chart(k, user, s) for s in one["specs"]]}
    elif row:
        mine, specs = row["user_id"] == user["id"], loads(row["charts"], [])
        send = k.store.one("SELECT every, day, people, next_on FROM dashboard_sends WHERE dashboard_id=?", (row["id"],)) if mine else None
        shown = {"id": row["id"], "name": row["name"], "by_name": row["by_name"], "mine": mine, "shared": bool(row["shared"]),
                 "charts": [_chart(k, user, s) for s in specs], "send": send and {**send, "people": loads(send["people"], [])}}
    copies = k.store.query("SELECT * FROM dashboard_copies WHERE user_id=? ORDER BY due_on DESC, rowid DESC LIMIT 12", (user["id"],))
    return {"ready_made": [{"id": i, "title": r["title"], "about": r["about"], "charts": len(r["specs"])} for i, r in ready.items()], "policy": _pack(k).ref, "dashboards": [{"id": r["id"], "name": r["name"], "mine": r["user_id"] == user["id"], "by_name": r["by_name"]} for r in rows], "open": shown,
            "received": [{"id": f"{c['dashboard_id']}:{c['due_on']}", "name": c["name"], "by_name": c["by_name"], "due_on": c["due_on"], "at": c["at"], "charts": loads(c["charts"], [])} for c in copies],
            "reports": {i: {"title": r["title"], "dimensions": r["dimensions"]} for i, r in reports.allowed(k, user)["reports"].items()},
            "saved": [{"name": s["name"], "spec": s["spec"]} for s in reports.saved(k, user)], "every": tables["every"],
            "weekdays": {str(d): name for d, name in tables["weekdays"].items()}, "people": [{"id": u["id"], "name": u["name"]} for u in _readers(k)]}


def _own(k: Any, user: dict[str, Any], dashboard_id: str) -> dict[str, Any]:
    row = k.store.one("SELECT * FROM dashboards WHERE id=? AND user_id=? AND removed=0", (dashboard_id, user["id"]))
    if not row:
        raise Refused("That dashboard is not yours to change.", 404)
    return row


def make(k: Any, user: dict[str, Any], name: str) -> dict[str, Any]:
    _ready(k, user)
    name = " ".join(name.split())
    _check(k, user, name_length=len(name))
    with _lock:
        row = k.store.one("SELECT id FROM dashboards WHERE user_id=? AND name=?", (user["id"], name))
        dashboard_id = row["id"] if row else f"DASH-{k.store.one('SELECT COUNT(*) AS n FROM dashboards')['n'] + 1}"
        with k.store.tx() as conn:                                         # the same name again opens the one there is
            conn.execute("""INSERT INTO dashboards (id, user_id, by_name, name, charts) VALUES (?,?,?,?,'[]')
                            ON CONFLICT (user_id, name) DO UPDATE SET charts=CASE WHEN removed=1 THEN '[]' ELSE charts END, removed=0""",
                         (dashboard_id, user["id"], user["name"], name))
        if not row:
            _log(k, f"human:{user['id']}", "made", dashboard_id)
    return page(k, user, dashboard_id)


def change(k: Any, user: dict[str, Any], dashboard_id: str, body: dict[str, Any]) -> dict[str, Any]:
    """add or remove a chart, share, send (or stop sending), delete. Only the person who made it can."""
    _ready(k, user)
    what = str(body.get("what") or "")
    with _lock:
        row = _own(k, user, dashboard_id)
        charts, more = loads(row["charts"], []), {}
        if what == "add":
            spec, problems = check_spec(body.get("spec"), reports.allowed(k, user))
            if spec is None:
                raise Refused("That chart cannot be added: " + "; ".join(problems), 422)
            if spec not in charts:
                _check(k, user, charts=len(charts) + 1)
                charts.append(spec)
        elif what == "remove" and isinstance(body.get("chart"), int) and 0 <= body["chart"] < len(charts):
            del charts[body["chart"]]
        elif what in ("share", "delete", "stop"):
            more = {"on": body.get("on") is True} if what == "share" else {}
        elif what == "send":
            people, every = sorted({str(p) for p in body.get("people") or []}), str(body.get("every") or "")
            day = body["day"] if isinstance(body.get("day"), int) else None
            readers = {u["id"] for u in _readers(k)}
            _check(k, user, every=every, day=day, people=len(people), people_without_reports=len(set(people) - readers))
            more = {"every": every, "day": day, "people": len(people)}
        else:
            raise Refused("That cannot be done with a dashboard.", 422)
        with k.store.tx() as conn:
            if what in ("add", "remove"):
                conn.execute("UPDATE dashboards SET charts=? WHERE id=?", (dumps(charts), dashboard_id))
            elif what == "share":
                conn.execute("UPDATE dashboards SET shared=? WHERE id=?", (int(more["on"]), dashboard_id))
            elif what == "send":
                conn.execute("INSERT OR REPLACE INTO dashboard_sends VALUES (?,?,?,?,?)",
                             (dashboard_id, every, day, dumps(people), _next(date.fromisoformat(k.clock.today()), every, day).isoformat()))
            if what in ("stop", "delete"):
                conn.execute("DELETE FROM dashboard_sends WHERE dashboard_id=?", (dashboard_id,))
            if what == "delete":
                conn.execute("UPDATE dashboards SET removed=1, shared=0 WHERE id=?", (dashboard_id,))
        _log(k, f"human:{user['id']}", what, dashboard_id, **more)
    return page(k, user, dashboard_id)
