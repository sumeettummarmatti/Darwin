"""Journeys: a guided plan of dated tasks for a person, their manager and HR.

* Templates, who may start one, and lateness: policies/journeys.
* A private journey is seen by the person and by HR. The manager sees nothing, and no count gives it away.
* Only the owner of a task can tick it. Every move is in the history log; a private one is logged without its name.
"""
from __future__ import annotations

import threading
from datetime import date, timedelta
from typing import Any

from apps.api.routes import _work_calendar as calendar
from apps.api.routes._kernel_record import NotRecorded, record_own
from apps.api.routes._quiet_rules import evaluate_quietly
from core import org

SCHEMA = ("""CREATE TABLE IF NOT EXISTS journeys (id TEXT PRIMARY KEY, person_id TEXT NOT NULL, template TEXT NOT NULL, start TEXT NOT NULL,
             started_by TEXT NOT NULL, state TEXT NOT NULL, created_at TEXT NOT NULL)""",
          """CREATE TABLE IF NOT EXISTS journey_tasks (journey_id TEXT NOT NULL, task_id TEXT NOT NULL, title TEXT NOT NULL, who TEXT NOT NULL, page TEXT,
             due TEXT NOT NULL, done_by TEXT, done_at TEXT, PRIMARY KEY (journey_id, task_id))""")
_lock = threading.Lock()


class JourneyError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _pack(k: Any) -> Any:
    return k.registry.pack("journeys", k.clock.today())


def _ready(k: Any) -> None:
    with k.store.tx() as conn:
        for statement in SCHEMA:
            conn.execute(statement)


def _is_hr(k: Any, user: dict[str, Any]) -> bool:
    return bool(set(user["roles"]) & set(_pack(k).tables["hr"]["roles"]))


def _private(k: Any, template: str) -> bool:
    return bool(_pack(k).tables["private"].get(template, False))


def _record(k: Any, user: dict[str, Any], move: str, journey_id: str, template: str, part: str = "") -> None:
    """Through the kernel, before the page saves anything. A private journey is recorded without its name."""
    try:
        record_own(k, user, f"journey.{move}", {"journey": journey_id, "template": "private" if _private(k, template) else template}, f"journey:{journey_id}:{move}:{part}")
    except NotRecorded as exc:
        raise JourneyError(str(exc), 409) from None


def _sides(k: Any, user: dict[str, Any], row: dict[str, Any]) -> set[str]:
    """Which task owners this user stands for on this journey. Empty means they may not know about it."""
    me = org.person_for_user(k, user)
    if me == row["person_id"]:
        return {"person"}                              # HR staff do not act as HR on their own journey
    sides = {"hr"} if _is_hr(k, user) else set()
    if me and not _private(k, row["template"]) and org.manager_of(k, row["person_id"]) == me:
        sides.add("manager")
    return sides


def _view(k: Any, row: dict[str, Any], sides: set[str]) -> dict[str, Any]:
    today, rules = date.fromisoformat(k.clock.today()), _pack(k)
    tasks = []
    for t in k.store.query("SELECT * FROM journey_tasks WHERE journey_id=? ORDER BY due, rowid", (row["id"],)):
        over = (today - date.fromisoformat(t["due"])).days
        tasks.append({**t, "late": not t["done_at"] and rules.evaluate({"days_over": over}).outputs["late"], "yours": t["who"] in sides})
    left = [t for t in tasks if not t["done_at"]]
    state = "stopped" if row["state"] == "stopped" else "done" if not left else "late" if any(t["late"] for t in left) else "on_track"
    template = rules.tables["templates"][row["template"]]
    return {**row, "state": state, "label": template["label"], "about": template["about"], "private": _private(k, row["template"]),
            "questions": rules.tables["questions"]["private" if _private(k, row["template"]) else "default"],
            "name": k.sor.person(row["person_id"])["display_name"], "tasks": tasks, "done": len(tasks) - len(left)}


def page(k: Any, user: dict[str, Any]) -> dict[str, Any]:
    _ready(k)
    me, rules, hr = org.person_for_user(k, user), _pack(k), _is_hr(k, user)
    mine, others = [], []
    for row in k.store.query("SELECT * FROM journeys ORDER BY created_at DESC, rowid DESC"):
        sides = _sides(k, user, row)
        if sides:
            (mine if sides == {"person"} else others).append(_view(k, row, sides))
    reports = org.reports_of(k, me) if me else []
    people = [p["id"] for p in k.sor.people("employee")] if hr else reports
    live = [j for j in others if j["state"] in ("on_track", "late")]
    # A journey a manager cannot see must not show up as a gap either, so only visible ones count here.
    on_one = {j["person_id"] for j in live}
    return {"policy": rules.ref, "today": k.clock.today(), "mine": mine, "team": others if hr or reports else None,
            "waiting": [{"journey": j["id"], "person": j["name"], "label": j["label"], **t} for j in live for t in j["tasks"] if t["yours"] and not t["done_at"]],
            "numbers": {"live": len(live), "late": sum(j["state"] == "late" for j in live), "without": sum(p not in on_one for p in reports)},
            "templates": [{"id": i, "label": t["label"], "about": t["about"], "private": _private(k, i), "kind": rules.tables["kinds"][i],
                           "questions": rules.tables["questions"]["private" if _private(k, i) else "default"], "tasks": t["tasks"]} for i, t in rules.tables["templates"].items()],
            "people": sorted(({"id": p, "name": k.sor.person(p)["display_name"]} for p in people if p != me), key=lambda p: p["name"]), "me": me}


def start(k: Any, user: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    me, person_id, template = org.person_for_user(k, user), str(body.get("person_id") or ""), str(body.get("template") or "")
    by = "person" if person_id and person_id == me else "hr" if _is_hr(k, user) else "manager" if me and person_id in org.reports_of(k, me) else None
    if not by or not k.sor.person(person_id):
        raise JourneyError("You can start a journey for yourself or for someone who reports to you.", 403)
    try:
        begins = date.fromisoformat(str(body.get("start") or k.clock.today()))
    except ValueError:
        raise JourneyError("Choose a start date.", 422) from None
    with _lock:
        _ready(k)
        tables = _pack(k).tables
        # Whether a private journey is already running is not something a manager or HR may learn by trying to start one.
        asks_private = by != "person" and _private(k, template)
        on_it = not asks_private and any(_view(k, r, set())["state"] in ("on_track", "late") for r in k.store.query(
            "SELECT * FROM journeys WHERE person_id=? AND template=?", (person_id, template)))
        shown = ("started_by",) if _private(k, template) else ("template", "started_by", "days_from_today")
        ruled = evaluate_quietly(k, "journeys", {"template": template if template in tables["templates"] else "unknown", "started_by": by, "already_on_it": on_it,
                                            "days_from_today": (begins - date.fromisoformat(k.clock.today())).days}, user, shown)
        if not ruled.ok:
            raise JourneyError(f"{ruled.error[0].upper()}{ruled.error[1:]} (rule {ruled.error_rule}).", 409)
        journey_id, off = f"JRN-{k.store.one('SELECT COUNT(*) AS n FROM journeys')['n'] + 1}", calendar.holidays_off(k, person_id)
        _record(k, user, "started", journey_id, template)
        with k.store.tx() as conn:
            conn.execute("INSERT INTO journeys VALUES (?,?,?,?,?,?,?)", (journey_id, person_id, template, begins.isoformat(), by, "live", k.clock.now_iso()))
            for task in tables["templates"][template]["tasks"]:
                due = begins + timedelta(days=task["day"])
                while not calendar.is_working(k, due, off):
                    due += timedelta(days=1)
                conn.execute("INSERT INTO journey_tasks VALUES (?,?,?,?,?,?,?,?)", (journey_id, task["id"], task["title"], task["who"], task.get("page"), due.isoformat(), None, None))
    return page(k, user)


def tick(k: Any, user: dict[str, Any], journey_id: str, task_id: str) -> dict[str, Any]:
    with _lock:
        row, sides = _find(k, user, journey_id)
        task = k.store.one("SELECT * FROM journey_tasks WHERE journey_id=? AND task_id=?", (journey_id, task_id))
        if not task or row["state"] == "stopped":
            raise JourneyError("That task is not open.", 409)
        if task["who"] not in sides:
            raise JourneyError({"person": "Only they can tick that one.", "manager": "That one is for their manager.", "hr": "That one is for HR."}[task["who"]], 403)
        if not task["done_at"]:
            _record(k, user, "ticked", journey_id, row["template"], task_id)
            with k.store.tx() as conn:
                conn.execute("UPDATE journey_tasks SET done_by=?, done_at=? WHERE journey_id=? AND task_id=?", (user["name"], k.clock.now_iso(), journey_id, task_id))
    return page(k, user)


def stop(k: Any, user: dict[str, Any], journey_id: str) -> dict[str, Any]:
    """The side that started it, or HR, can stop it. What was done stays on record."""
    with _lock:
        row, sides = _find(k, user, journey_id)
        if row["started_by"] not in sides and not (_is_hr(k, user) and "hr" in sides and not _private(k, row["template"])):
            raise JourneyError("Only the person who started it, or HR, can stop it.", 403)
        if row["state"] != "stopped":
            _record(k, user, "stopped", journey_id, row["template"])
            with k.store.tx() as conn:
                conn.execute("UPDATE journeys SET state='stopped' WHERE id=?", (journey_id,))
    return page(k, user)


def _find(k: Any, user: dict[str, Any], journey_id: str) -> tuple[dict[str, Any], set[str]]:
    _ready(k)
    row = k.store.one("SELECT * FROM journeys WHERE id=?", (journey_id,))
    sides = _sides(k, user, row) if row else set()
    if not sides:
        raise JourneyError("There is no journey like that for you to open.", 404)
    return row, sides
