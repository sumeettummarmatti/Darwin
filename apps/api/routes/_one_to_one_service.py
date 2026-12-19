"""One-to-ones between a person and their manager, and the person's development plan.

* A new meeting is always between a person and their current manager. After a change of manager, past meetings stay with
  the two people who were in them; the new manager starts fresh.
* Agenda points and actions are shared by the two. A private note is returned only to the person who wrote it.
* HR cannot open a meeting. The log says that one was planned or held, never what was said.
"""
from __future__ import annotations

import threading
from datetime import date
from typing import Any

from apps.api.routes._private_words import sounds_private
from core import org
from core.audit import AuditEntry
from core.db import dumps, loads

SCHEMA = ("""CREATE TABLE IF NOT EXISTS one_to_ones (id TEXT PRIMARY KEY, person_id TEXT NOT NULL, manager_id TEXT NOT NULL, day TEXT NOT NULL, time TEXT NOT NULL,
             state TEXT NOT NULL, UNIQUE (person_id, manager_id, day))""",
          # kind: point (agenda), action, note (private to its author)
          """CREATE TABLE IF NOT EXISTS one_to_one_lines (id INTEGER PRIMARY KEY AUTOINCREMENT, meeting_id TEXT NOT NULL, author_id TEXT NOT NULL, kind TEXT NOT NULL,
             text TEXT NOT NULL, done INTEGER NOT NULL DEFAULT 0, UNIQUE (meeting_id, author_id, kind, text))""",
          """CREATE TABLE IF NOT EXISTS development_goals (id TEXT PRIMARY KEY, person_id TEXT NOT NULL, title TEXT NOT NULL, why TEXT NOT NULL, steps TEXT NOT NULL,
             state TEXT NOT NULL, agreed_by TEXT, at TEXT NOT NULL)""")
_lock = threading.Lock()


class MeetingError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _pack(k: Any) -> Any:
    return k.registry.pack("one_to_ones", k.clock.today())


def _ready(k: Any) -> None:
    with k.store.tx() as conn:
        for statement in SCHEMA:
            conn.execute(statement)


def _me(k: Any, user: dict[str, Any]) -> str:
    _ready(k)
    person_id = org.person_for_user(k, user)
    if not person_id:
        raise MeetingError("Your sign-in has no employee record.", 404)
    return person_id


def _name(k: Any, person_id: str | None) -> str | None:
    person = k.sor.person(person_id) if person_id else None
    return person["display_name"] if person else None


def _log(k: Any, user: dict[str, Any], move: str, about: str, rules: Any = None) -> None:
    k.audit.append(AuditEntry(actor=k.principal(user["id"]).label, action=f"one_to_one.{move}", kind="step", outcome="ok", policy_versions=[_pack(k).ref],
                              rule_ids=rules.rule_ids if rules else [], inputs={"id": about}))


def _check(k: Any, user: dict[str, Any], **facts: Any) -> Any:
    ruled = k.pdp.evaluate("one_to_ones", facts, actor=f"human:{user['id']}")
    if not ruled.ok:
        raise MeetingError(f"{ruled.error[0].upper()}{ruled.error[1:]} (rule {ruled.error_rule}).", 422)
    return ruled


def _meeting(k: Any, row: dict[str, Any], me: str) -> dict[str, Any]:
    lines = k.store.query("SELECT * FROM one_to_one_lines WHERE meeting_id=? AND (kind!='note' OR author_id=?) ORDER BY id", (row["id"], me))
    return {**row, "with": _name(k, row["manager_id"] if row["person_id"] == me else row["person_id"]),
            "lines": [{"id": x["id"], "kind": x["kind"], "text": x["text"], "done": bool(x["done"]), "by": "You" if x["author_id"] == me else _name(k, x["author_id"])} for x in lines]}


def _goals(k: Any, person_id: str) -> list[dict[str, Any]]:
    return [{**g, "steps": loads(g["steps"], [])} for g in k.store.query("SELECT * FROM development_goals WHERE person_id=? AND state!='dropped' ORDER BY at DESC, rowid DESC", (person_id,))]


def page(k: Any, user: dict[str, Any]) -> dict[str, Any]:
    me, rules, today = _me(k, user), _pack(k), k.clock.today()
    meetings = [_meeting(k, r, me) for r in k.store.query("SELECT * FROM one_to_ones WHERE (person_id=? OR manager_id=?) AND state!='cancelled' ORDER BY day", (me, me))]
    team = []
    for person in org.reports_of(k, me):
        held = [m["day"] for m in meetings if m["person_id"] == person and m["state"] == "held"]
        since = (date.fromisoformat(today) - date.fromisoformat(max(held))).days if held else None
        planned = min((m["day"] for m in meetings if m["person_id"] == person and m["state"] == "planned"), default=None)
        overdue = not planned and (since is None or rules.evaluate({"days_since": since}).outputs["overdue"])
        team.append({"person_id": person, "name": _name(k, person), "since": since, "planned": planned, "overdue": overdue, "goals": _goals(k, person)})
    return {"policy": rules.ref, "today": today, "me": me, "manager": _name(k, org.manager_of(k, me)), "starters": rules.tables["starters"]["items"],
            "planned": [m for m in meetings if m["state"] == "planned"], "held": [m for m in meetings if m["state"] == "held"][::-1], "goals": _goals(k, me),
            "team": sorted(team, key=lambda t: (not t["overdue"], t["name"]))}


def plan(k: Any, user: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    """Either side can plan it. The same day with the same person is the same meeting."""
    me = _me(k, user)
    other = str(body.get("person_id") or "")
    if other and other not in org.reports_of(k, me):
        raise MeetingError("You can plan a one-to-one with your manager or with someone who reports to you.", 403)
    person, manager = (other, me) if other else (me, org.manager_of(k, me))
    if not manager:
        raise MeetingError("There is no manager on your record.", 409)
    try:
        day, time = date.fromisoformat(str(body.get("day"))), str(body.get("time") or "10:00")
        hour, minute = (int(x) for x in time.split(":"))
        if not (0 <= hour < 24 and 0 <= minute < 60):
            raise ValueError
    except ValueError:
        raise MeetingError("Choose a day and a time.", 422) from None
    ruled = _check(k, user, days_ahead=(day - date.fromisoformat(k.clock.today())).days)
    with _lock, k.store.tx() as conn:
        meeting_id = f"OTO-{person}-{manager}-{day.isoformat()}"
        made = conn.execute("INSERT INTO one_to_ones VALUES (?,?,?,?,?,'planned') ON CONFLICT(id) DO UPDATE SET time=excluded.time, state='planned' WHERE state!='held'",
                            (meeting_id, person, manager, day.isoformat(), f"{hour:02}:{minute:02}")).rowcount
    if made:
        _log(k, user, "planned", meeting_id, ruled)
    return page(k, user)


def change(k: Any, user: dict[str, Any], meeting_id: str, body: dict[str, Any]) -> dict[str, Any]:
    """point, action and note add a line; tick marks an action; held and cancel close a planned meeting."""
    me, what = _me(k, user), str(body.get("what") or "")
    with _lock:
        row = k.store.one("SELECT * FROM one_to_ones WHERE id=? AND (person_id=? OR manager_id=?) AND state!='cancelled'", (meeting_id, me, me))
        if not row:
            raise MeetingError("There is no meeting like that for you to open.", 404)
        ruled = None
        if what in ("point", "action", "note"):
            text = str(body.get("text") or "").strip()
            if what != "note" and sounds_private(k, text):      # the other side of this meeting may be who it is about
                raise MeetingError("This sounds private, so it was not shared with the other person. Use Speak up, or keep it as a note only you can see.", 409)
            ruled = _check(k, user, length=len(text))
            sql, args = "INSERT OR IGNORE INTO one_to_one_lines (meeting_id, author_id, kind, text) VALUES (?,?,?,?)", (meeting_id, me, what, text)
        elif what == "tick":
            sql, args = "UPDATE one_to_one_lines SET done=1-done WHERE meeting_id=? AND id=? AND kind='action'", (meeting_id, body.get("line"))
        elif what in ("held", "cancel") and row["state"] == "planned":
            if what == "held" and row["day"] > k.clock.today():
                raise MeetingError("That day has not come yet.", 409)
            sql, args = "UPDATE one_to_ones SET state=? WHERE id=?", ("held" if what == "held" else "cancelled", meeting_id)
        else:
            raise MeetingError("That cannot be done with this meeting now.", 409)
        with k.store.tx() as conn:
            conn.execute(sql, args)
        _log(k, user, what, meeting_id, ruled)
    return page(k, user)


def add_goal(k: Any, user: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    """A person writes their own goal. Their manager agrees to it; nobody sets one for them."""
    me, title, why = _me(k, user), str(body.get("title") or "").strip(), str(body.get("why") or "").strip()[:500]
    steps = list(dict.fromkeys(str(s).strip()[:200] for s in (body.get("steps") if isinstance(body.get("steps"), list) else []) if str(s).strip()))
    with _lock:
        live = [g for g in _goals(k, me) if g["state"] == "open"]
        if any(g["title"] == title for g in live):
            return page(k, user)
        ruled = _check(k, user, open_goals=len(live), steps=len(steps), length=len(title))
        goal_id = f"DEV-{k.store.one('SELECT COUNT(*) AS n FROM development_goals')['n'] + 1}"
        with k.store.tx() as conn:
            conn.execute("INSERT INTO development_goals VALUES (?,?,?,?,?,'open',NULL,?)", (goal_id, me, title, why, dumps([{"text": s, "done": False} for s in steps]), k.clock.now_iso()))
        _log(k, user, "goal_added", goal_id, ruled)
    return page(k, user)


def change_goal(k: Any, user: dict[str, Any], goal_id: str, body: dict[str, Any]) -> dict[str, Any]:
    """step and drop: the person. agree: their current manager. A goal closes itself when every step is done."""
    me, what = _me(k, user), str(body.get("what") or "")
    with _lock:
        goal = k.store.one("SELECT * FROM development_goals WHERE id=?", (goal_id,))
        own = bool(goal) and goal["person_id"] == me
        if not goal or not (own or org.manager_of(k, goal["person_id"]) == me):
            raise MeetingError("There is no goal like that for you to open.", 404)
        steps, n = loads(goal["steps"], []), body.get("step")
        if what == "step" and own and goal["state"] != "dropped" and isinstance(n, int) and 0 <= n < len(steps):
            steps[n]["done"] = not steps[n]["done"]
            sql, args = "UPDATE development_goals SET steps=?, state=? WHERE id=?", (dumps(steps), "done" if all(s["done"] for s in steps) else "open", goal_id)
        elif what == "drop" and own:
            sql, args = "UPDATE development_goals SET state='dropped' WHERE id=?", (goal_id,)
        elif what == "agree" and not own:
            sql, args = "UPDATE development_goals SET agreed_by=COALESCE(agreed_by, ?) WHERE id=?", (user["name"], goal_id)
        else:
            raise MeetingError("Only they can change that. A manager agrees to a goal." if not own else "Your manager agrees to it, not you.", 403)
        with k.store.tx() as conn:
            conn.execute(sql, args)
        _log(k, user, f"goal_{what}", goal_id)
    return page(k, user)
