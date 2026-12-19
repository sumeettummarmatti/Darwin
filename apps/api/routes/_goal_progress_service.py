"""Progress on agreed goals: updates, smaller activities, and work a manager hands down to their team.

* Goals themselves are agreed in the review cycle (workflow performance_review). This file only reads them.
* Only the person reports their own progress. Their managers read it; nobody can change it for them.
* Work handed down arrives as an activity with a target. The manager's goal then shows how far the team is.
* HR and department heads see averages for a department, and never for a group smaller than the rules allow.
* Nothing here feeds a rating: the review cycle does not read these tables.
"""
from __future__ import annotations

import hashlib
import threading
from datetime import date
from typing import Any

from apps.api.routes._kernel_record import NotRecorded, record_own
from apps.api.routes._private_words import sounds_private
from core import org
from core.db import loads

SCHEMA = ("""CREATE TABLE IF NOT EXISTS goal_updates (id TEXT PRIMARY KEY, person_id TEXT NOT NULL, goal_id TEXT NOT NULL, percent INTEGER NOT NULL,
             state TEXT NOT NULL, note TEXT NOT NULL, at TEXT NOT NULL)""",
          """CREATE TABLE IF NOT EXISTS goal_activities (id TEXT PRIMARY KEY, person_id TEXT NOT NULL, goal_id TEXT, title TEXT NOT NULL, target TEXT NOT NULL, due TEXT,
             percent INTEGER NOT NULL DEFAULT 0, from_person TEXT, from_goal TEXT, at TEXT NOT NULL)""")
_lock = threading.Lock()


class GoalError(Exception):
    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


def _pack(k: Any) -> Any:
    return k.registry.pack("goals", k.clock.today())


def _me(k: Any, user: dict[str, Any]) -> str:
    with k.store.tx() as conn:
        for statement in SCHEMA:
            conn.execute(statement)
    me = org.person_for_user(k, user)
    if not me:
        raise GoalError("Your sign-in has no employee record, so there are no goals to show.", 404)
    return me


def _check(k: Any, user: dict[str, Any], **facts: Any) -> None:
    ruled = k.pdp.evaluate("goals", facts, actor=f"human:{user['id']}")
    if not ruled.ok:
        raise GoalError(f"{ruled.error[0].upper()}{ruled.error[1:]} (rule {ruled.error_rule}).")


def _record(k: Any, user: dict[str, Any], event: str, about: str, key: str) -> None:
    try:
        record_own(k, user, event, {"id": about}, key)
    except NotRecorded as exc:
        raise GoalError(str(exc), 409) from None


# ── reading ───────────────────────────────────────────────────────────────────

def _goal_id(run_id: str, n: int) -> str:
    """A fixed id for a goal that does not give away the process behind it."""
    return "GOAL-" + hashlib.sha256(f"{run_id}:{n}".encode()).hexdigest()[:12].upper()


def _agreed(k: Any) -> dict[str, list[dict[str, Any]]]:
    """Everybody's agreed goals, from the latest review run in which a manager approved them."""
    out: dict[str, list[dict[str, Any]]] = {}
    for run in k.store.query("SELECT id, subject FROM workflow_runs WHERE workflow='performance_review' ORDER BY created_at, id"):
        steps = k.orchestrator.steps(run["id"])
        if (steps.get("record_goals") or {}).get("status") == "done":
            out[run["subject"]] = [{**g, "id": _goal_id(run["id"], n)} for n, g in enumerate(steps["check_goals"]["outputs"]["goals"])]
    return out


def _plan(k: Any, person_id: str, goals: list[dict[str, Any]], rules: Any) -> dict[str, Any]:
    """One person's goals with progress. The figure for the whole plan comes from the rules."""
    today, rows = date.fromisoformat(k.clock.today()), []
    for g in goals:
        updates = k.store.query("SELECT percent, state, note, at FROM goal_updates WHERE goal_id=? ORDER BY at DESC, rowid DESC", (g["id"],))
        team = k.store.query("SELECT * FROM goal_activities WHERE from_goal=? ORDER BY rowid", (g["id"],))
        rows.append({**g, "percent": updates[0]["percent"] if updates else 0, "state": updates[0]["state"] if updates else None, "updates": updates,
                     "activities": k.store.query("SELECT * FROM goal_activities WHERE goal_id=? ORDER BY rowid", (g["id"],)),
                     "handed": [{"id": a["id"], "name": k.sor.person(a["person_id"])["display_name"], "title": a["title"], "target": a["target"], "percent": a["percent"]} for a in team]})
    last = max((u["at"] for g in rows for u in g["updates"]), default=None)
    ruled = rules.evaluate({"points": sum(g["percent"] * g["weight"] for g in rows), "weight": sum(g["weight"] for g in rows),
                            "days_since_update": (today - date.fromisoformat(last[:10])).days if last else None}).outputs
    return {"person_id": person_id, "name": k.sor.person(person_id)["display_name"], "goals": rows, "achievement": ruled["achievement"], "last_update": last,
            "needs_update": bool(rows) and (last is None or ruled["needs_update"])}


def _departments(k: Any, agreed: dict[str, list[dict[str, Any]]], rules: Any) -> list[dict[str, Any]]:
    groups: dict[str, list[int]] = {}
    for person_id, goals in agreed.items():
        where = org.department_of(k, person_id)
        groups.setdefault(where["name"] if where else "No department", []).append(_plan(k, person_id, goals, rules)["achievement"])
    return sorted(({"name": name, "people": len(all_), "average": round(sum(all_) / len(all_)) if rules.evaluate({"group_size": len(all_)}).outputs["show_group"] else None}
                   for name, all_ in groups.items()), key=lambda d: d["name"])


def page(k: Any, user: dict[str, Any]) -> dict[str, Any]:
    me, rules, agreed = _me(k, user), _pack(k), _agreed(k)
    team = [_plan(k, p, agreed.get(p, []), rules) for p in org.reports_of(k, me)]
    loose = k.store.query("SELECT * FROM goal_activities WHERE person_id=? AND goal_id IS NULL ORDER BY rowid", (me,))
    return {"policy": rules.ref, "states": rules.tables["states"], "today": k.clock.today(), "mine": _plan(k, me, agreed.get(me, []), rules),
            "from_manager": [{**a, "from": k.sor.person(a["from_person"])["display_name"]} for a in loose],
            "team": sorted(team, key=lambda t: (not t["needs_update"], t["name"])),
            "departments": _departments(k, agreed, rules) if set(user["roles"]) & set(rules.tables["company_view"]["roles"]) else None}


# ── changing ──────────────────────────────────────────────────────────────────

def _my_goal(k: Any, me: str, goal_id: str) -> dict[str, Any]:
    goal = next((g for g in _agreed(k).get(me, []) if g["id"] == goal_id), None)
    if not goal:
        raise GoalError("That is not one of your agreed goals.", 404)
    return goal


def _number(value: Any) -> int:
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        raise GoalError("Give progress as a whole number.") from None


def _key(body: dict[str, Any], me: str) -> str:
    key = str(body.get("idempotency_key") or "")
    if not key:
        raise GoalError("Load the page again and send it once more.")
    return f"{me}:{key}"


def update(k: Any, user: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    me, goal_id = _me(k, user), str(body.get("goal_id") or "")
    key = _key(body, me)
    _my_goal(k, me, goal_id)
    percent, state, note = _number(body.get("percent")), str(body.get("state") or ""), str(body.get("note") or "").strip()[:500]
    _check(k, user, percent=percent, state=state, note_length=len(note), private_words=sounds_private(k, note))
    with _lock:
        _record(k, user, "goal.updated", goal_id, f"goal:update:{key}")
        with k.store.tx() as conn:
            conn.execute("INSERT OR IGNORE INTO goal_updates VALUES (?,?,?,?,?,?,?)", (key, me, goal_id, percent, state, note, k.clock.now_iso()))
    return page(k, user)


def _due(k: Any, value: Any) -> tuple[str | None, int | None]:
    if not value:
        return None, None
    try:
        day = date.fromisoformat(str(value))
    except ValueError:
        raise GoalError("Choose a date.") from None
    return day.isoformat(), (day - date.fromisoformat(k.clock.today())).days


def _open(k: Any, person_id: str) -> int:
    return k.store.one("SELECT COUNT(*) AS n FROM goal_activities WHERE person_id=? AND percent<100", (person_id,))["n"]


def add_activity(k: Any, user: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    """A smaller piece of work under one of your own goals."""
    me, goal_id = _me(k, user), str(body.get("goal_id") or "")
    key = _key(body, me)
    _my_goal(k, me, goal_id)
    title, target, (due, left) = str(body.get("title") or "").strip()[:160], str(body.get("target") or "").strip()[:80], _due(k, body.get("due"))
    with _lock:
        if not k.store.one("SELECT 1 FROM goal_activities WHERE id=?", (key,)):
            _check(k, user, title_length=len(title), days_left=left, open_activities=_open(k, me), private_words=sounds_private(k, f"{title} {target}"))
            _record(k, user, "goal.activity_added", goal_id, f"goal:activity:{key}")
            with k.store.tx() as conn:
                conn.execute("INSERT OR IGNORE INTO goal_activities VALUES (?,?,?,?,?,?,0,NULL,NULL,?)", (key, me, goal_id, title, target, due, k.clock.now_iso()))
    return page(k, user)


def hand_down(k: Any, user: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    """Give the people who report to you a part of one of your goals, each with a target of their own."""
    me, goal_id = _me(k, user), str(body.get("goal_id") or "")
    key = _key(body, me)
    _my_goal(k, me, goal_id)
    title, (due, left) = str(body.get("title") or "").strip()[:160], _due(k, body.get("due"))
    people = {str(p.get("person_id")): str(p.get("target") or "").strip()[:80] for p in body.get("people") or [] if isinstance(p, dict)}
    with _lock:
        if not k.store.one("SELECT 1 FROM goal_activities WHERE id LIKE ?", (f"{key}:%",)):
            _check(k, user, title_length=len(title), days_left=left, receivers=len(people), all_report_to_me=set(people) <= set(org.reports_of(k, me)),
                   open_activities=max((_open(k, p) for p in people), default=0), private_words=sounds_private(k, " ".join([title, *people.values()])))
            _record(k, user, "goal.handed_down", goal_id, f"goal:handed:{key}")
            with k.store.tx() as conn:
                for person_id, target in people.items():
                    conn.execute("INSERT OR IGNORE INTO goal_activities VALUES (?,?,NULL,?,?,?,0,?,?,?)", (f"{key}:{person_id}", person_id, title, target, due, me, goal_id, k.clock.now_iso()))
    return page(k, user)


def move_activity(k: Any, user: dict[str, Any], activity_id: str, body: dict[str, Any]) -> dict[str, Any]:
    """Report progress on an activity of yours, or file one your manager gave you under a goal of yours."""
    me = _me(k, user)
    with _lock:
        row = k.store.one("SELECT * FROM goal_activities WHERE id=? AND person_id=?", (activity_id, me))
        if not row:
            raise GoalError("That is not one of your activities.", 404)
        percent = _number(body.get("percent", row["percent"]))
        goal_id = row["goal_id"] or (str(body["goal_id"]) if body.get("goal_id") else None)
        if goal_id:
            _my_goal(k, me, goal_id)
        if (percent, goal_id) != (row["percent"], row["goal_id"]):
            _check(k, user, percent=percent)
            count = k.store.one("SELECT COUNT(*) AS n FROM lifecycle_events WHERE person_id=? AND event='goal.activity_moved'", (me,))["n"]
            _record(k, user, "goal.activity_moved", activity_id, f"goal:moved:{activity_id}:{count}:{percent}")
            with k.store.tx() as conn:
                conn.execute("UPDATE goal_activities SET percent=?, goal_id=? WHERE id=?", (percent, goal_id, activity_id))
    return page(k, user)
