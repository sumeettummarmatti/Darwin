"""New joiners: HR starts onboarding for many people at once; each joiner finishes a short list before day one.

* Who may start, how many, how early, and the joiner's list: policies/joiners. The work itself is the onboarding workflow.
* One person has one onboarding. Anyone who cannot be started is left out and named, with the rule; the rest still start.
* A joiner sees only their own list. Their answers are seen by their manager and HR.
"""
from __future__ import annotations

import threading
from datetime import date
from typing import Any

from core import org
from core.audit import AuditEntry

SCHEMA = """CREATE TABLE IF NOT EXISTS joiner_answers (person_id TEXT NOT NULL, task_id TEXT NOT NULL, answer TEXT NOT NULL, at TEXT NOT NULL,
            PRIMARY KEY (person_id, task_id))"""
_lock = threading.Lock()


class JoinerError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _pack(k: Any) -> Any:
    return k.registry.pack("joiners", k.clock.today())


def _waiting(k: Any) -> list[dict[str, Any]]:
    """Everyone who has accepted and not joined yet, soonest first."""
    people = [p for p in k.sor.people("employee") if p["attrs"].get("status") == "pre_joining" and p["attrs"].get("date_of_joining")]
    return sorted(people, key=lambda p: p["attrs"]["date_of_joining"])


def _run(k: Any, person_id: str) -> dict[str, Any] | None:
    return k.store.one("SELECT id, status FROM workflow_runs WHERE workflow='onboarding' AND subject=? ORDER BY created_at LIMIT 1", (person_id,))


def _days(k: Any, person: dict[str, Any]) -> int:
    return (date.fromisoformat(str(person["attrs"]["date_of_joining"])) - date.fromisoformat(k.clock.today())).days


def _answers(k: Any, person_id: str) -> dict[str, str]:
    with k.store.tx() as conn:
        conn.execute(SCHEMA)
    return {r["task_id"]: r["answer"] for r in k.store.query("SELECT task_id, answer FROM joiner_answers WHERE person_id=?", (person_id,))}


def _name(k: Any, person_id: str | None) -> str | None:
    person = k.sor.person(person_id) if person_id else None
    return person["display_name"] if person else None


def _view(k: Any, person: dict[str, Any]) -> dict[str, Any]:
    run, answers, attrs, days = _run(k, person["id"]), _answers(k, person["id"]), person["attrs"], _days(k, person)
    steps = list(k.orchestrator.steps(run["id"]).values()) if run else []
    ruled = _pack(k).evaluate({"days_to_joining": days, "already_started": bool(run)})
    return {"person_id": person["id"], "name": person["display_name"], "role": attrs.get("role_title"), "joins": attrs["date_of_joining"], "days": days,
            "run_id": run and run["id"], "done": sum(s["status"] in ("done", "skipped") for s in steps), "steps": len(steps),
            "with_people": sum(s["status"] == "awaiting_human" for s in steps), "blocked": None if ruled.ok else ruled.error,
            "answers": answers, "manager": _name(k, org.manager_of(k, person["id"])), "buddy": _name(k, attrs.get("buddy_id"))}


def page(k: Any, user: dict[str, Any]) -> dict[str, Any]:
    me, rules = org.person_for_user(k, user), _pack(k)
    tasks, waiting = rules.tables["before_day_one"], _waiting(k)
    can_start = bool(set(user["roles"]) & set(rules.tables["starters"]["roles"]))
    people = [p for p in waiting if can_start or (me and org.manager_of(k, p["id"]) == me)]
    mine = next((p for p in waiting if p["id"] == me), None)
    return {"policy": rules.ref, "tasks": tasks, "most": rules.tables["limits"]["most_at_once"], "can_start": can_start,
            "joiners": [_view(k, p) for p in people if p["id"] != me], "mine": _view(k, mine) if mine else None}


def start(k: Any, user: dict[str, Any], chosen: list[Any]) -> dict[str, Any]:
    rules = _pack(k)
    if not set(user["roles"]) & set(rules.tables["starters"]["roles"]):
        raise JoinerError("HR starts onboarding.", 403)
    ids = list(dict.fromkeys(str(c) for c in chosen))
    actor = f"human:{user['id']}"
    with _lock:
        ruled = k.pdp.evaluate("joiners", {"chosen": len(ids)}, actor=actor)
        if not ruled.ok:
            raise JoinerError(f"{ruled.error.capitalize()} (rule {ruled.error_rule}).", 422)
        waiting, started, left_out = {p["id"]: p for p in _waiting(k)}, [], []
        for person_id in ids:
            person = waiting.get(person_id)
            if not person:
                left_out.append({"name": person_id, "why": "is not waiting to join"})
                continue
            ruled = k.pdp.evaluate("joiners", {"days_to_joining": _days(k, person), "already_started": bool(_run(k, person_id))}, actor=actor)
            if not ruled.ok:
                left_out.append({"name": person["display_name"], "why": f"{ruled.error} (rule {ruled.error_rule})"})
                continue
            k.orchestrator.start("onboarding", subject_id=person_id, inputs={"person_id": person_id}, principal=k.principal(user["id"]))
            started.append(person["display_name"])
    return {**page(k, user), "started": started, "left_out": left_out}


def answer(k: Any, user: dict[str, Any], task_id: str, text: str) -> dict[str, Any]:
    """A joiner's own list. Answering again replaces the answer."""
    me = org.person_for_user(k, user)
    if not any(p["id"] == me for p in _waiting(k)):
        raise JoinerError("This list is for people who have not started yet.", 403)
    task = next((t for t in _pack(k).tables["before_day_one"] if t["id"] == task_id), None)
    if not task:
        raise JoinerError("That is not on your list.", 404)
    text = text.strip()
    if task["answer"] == "text" and not text or task["answer"] == "choice" and text not in task["options"]:
        raise JoinerError("Write a few words first." if task["answer"] == "text" else "Choose one from the list.", 422)
    ruled = k.pdp.evaluate("joiners", {"intro_length": len(text)}, actor=f"human:{user['id']}")
    if not ruled.ok:
        raise JoinerError(f"{ruled.error.capitalize()} (rule {ruled.error_rule}).", 422)
    _answers(k, me)                                    # makes sure the table is there
    with k.store.tx() as conn:
        conn.execute("INSERT INTO joiner_answers VALUES (?,?,?,?) ON CONFLICT(person_id, task_id) DO UPDATE SET answer=excluded.answer, at=excluded.at",
                     (me, task_id, text if task["answer"] != "none" else "read", k.clock.now_iso()))
    k.audit.append(AuditEntry(actor=k.principal(user["id"]).label, action="joiner.answered", kind="step", outcome="ok", policy_versions=[_pack(k).ref],
                              rule_ids=ruled.rule_ids, inputs={"person_id": me, "task": task_id}))
    return page(k, user)
