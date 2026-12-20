"""Automations set up by clicking: when this happens to a person, do these steps.

* What was clicked is written as an ordinary workflow file and goes through the same checks as one written by hand.
* Every run goes through the kernel: limits, emergency stop, retries with one key, and the history log.
* It acts for the person who set it up, so it can never reach further than they can.
* It starts only for events after it was turned on. The event's number is in every step's key, so a restart cannot do a step twice.
* A step that fails goes to HR's Approvals, like any other process.
"""
from __future__ import annotations

import hashlib
import threading
from typing import Any

import yaml

from apps.api import workflow_files
from apps.api.routes import _org_dimensions as dims
from core.audit import AuditEntry
from core.db import dumps, loads

SCHEMA = ("""CREATE TABLE IF NOT EXISTS automations (id TEXT PRIMARY KEY, name TEXT NOT NULL UNIQUE, event TEXT NOT NULL, steps TEXT NOT NULL, user_id TEXT NOT NULL,
             by_name TEXT NOT NULL, is_on INTEGER NOT NULL DEFAULT 1, last_seq INTEGER NOT NULL, at TEXT NOT NULL)""",
          "CREATE TABLE IF NOT EXISTS automation_conditions (id TEXT PRIMARY KEY, only_for TEXT NOT NULL)")
_lock = threading.Lock()


class AutomationError(Exception):
    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


def _pack(k: Any) -> Any:
    return k.registry.pack("automations", k.clock.today())


def _ready(k: Any) -> None:
    with k.store.tx() as conn:
        for statement in SCHEMA:
            conn.execute(statement)


def _check(k: Any, user: dict[str, Any], **facts: Any) -> None:
    can_make = bool(set(user["roles"]) & set(_pack(k).tables["makers"]["roles"]))
    ruled = k.pdp.evaluate("automations", {"can_make": can_make, **facts}, actor=f"human:{user['id']}")
    if not ruled.ok:
        raise AutomationError(f"{ruled.error[0].upper()}{ruled.error[1:]} (rule {ruled.error_rule}).", 422 if can_make else 403)


def _log(k: Any, user: dict[str, Any], move: str, automation_id: str) -> None:
    k.audit.append(AuditEntry(actor=f"human:{user['id']}", action=f"automation.{move}", kind="step", outcome="ok", policy_versions=[_pack(k).ref], inputs={"automation": automation_id}))


def _step(n: int, kind: str, words: str, team: str, workflow: str) -> dict[str, Any]:
    """One clicked step as a workflow step. `words` is plain text: brackets that the engine would read are refused before this."""
    key = {"idempotency_key": f"{workflow}:{{{{inputs.event_number}}}}:{n}:v1"}
    if kind == "ticket":
        return {"id": f"step_{n}", "title": "Open an IT ticket", "connector": "it.ticketing", "action": "open_ticket", "compensation": "close_ticket", **key,
                "args": {"queue": "it-requests", "title": f"{words[:80]} ({{{{subject.id}}}})", "body": words, "priority": "normal"}}
    if kind == "message":
        return {"id": f"step_{n}", "title": "Send the manager a message", "connector": "mail", "action": "send", **key,
                "args": {"to": "{{subject.manager_id}}", "subject": "About {{subject.display_name}}", "body": words}}
    return {"id": f"step_{n}", "title": "Give a colleague a task", "skill": "perf.ask_person", "deterministic": True, "escalate_to_roles": [team],
            "args": {"task": "automation", "title": words[:80], "question": f"{words} (about {{{{subject.display_name}}}})", "summary": "An automation asks for this.", "fields": {}}}


def _conditions(k: Any, user: dict[str, Any], body: dict[str, Any]) -> dict[str, list[str]]:
    """Which departments, offices and grades it is kept to. Anything else about a person is refused by the rules."""
    said = body.get("only_for") if isinstance(body.get("only_for"), dict) else {}
    for part in said:
        _check(k, user, condition=str(part))
    return {part: sorted({str(v) for v in values}) for part, values in said.items() if isinstance(values, list) and values}


def _fits(person: dict[str, Any], only_for: dict[str, list[str]]) -> bool:
    return all(dims.dimension_of(person, part) in values for part, values in only_for.items())


def _words(only_for: dict[str, list[str]]) -> str:
    return ", ".join(" or ".join(dims.label_of(part, v) for v in values) for part, values in only_for.items())


def try_out(k: Any, user: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    """What would happen for one person. Nothing is sent, started or saved."""
    _ready(k)
    steps, only_for = _clicked(k, user, body)[2], _conditions(k, user, body)
    person = k.sor.person(str(body.get("person_id") or ""))
    if not person or person["kind"] != "employee":
        raise AutomationError("Choose an employee to try it on.")
    tables, manager = _pack(k).tables, k.sor.person(person["attrs"].get("manager_id") or "")
    goes_to = lambda s: {"ticket": "IT", "message": manager["display_name"] if manager else "their manager"}.get(s["kind"], tables["teams"].get(s["team"]))  # noqa: E731
    return {"person": person["display_name"], "starts": _fits(person, only_for), "only_for": _words(only_for),
            "steps": [{"label": tables["steps"][s["kind"]]["label"], "to": goes_to(s), "words": s["words"]} for s in steps]}


def _clicked(k: Any, user: dict[str, Any], body: dict[str, Any]) -> tuple[str, str, list[dict[str, Any]], str, str]:
    """Check what was clicked and write it as a workflow: name, event, steps, workflow id and its text."""
    tables = _pack(k).tables
    name, event = " ".join(str(body.get("name") or "").split()), str(body.get("event") or "")
    steps = [{"kind": str(s.get("kind")), "words": " ".join(str(s.get("words") or "").split()), "team": str(s.get("team") or "hr_ops")}
             for s in body.get("steps") or [] if isinstance(s, dict)]
    _check(k, user, name_length=len(name), event=event, steps=len(steps), name_taken=bool(k.store.one("SELECT 1 AS x FROM automations WHERE lower(name)=lower(?)", (name,))),
           words_length=min((len(s["words"]) for s in steps), default=None), has_codes=any(c in t for t in [name, *(s["words"] for s in steps)] for c in ("{{", "}}", "{%")))
    _check(k, user, words_length=max(len(s["words"]) for s in steps))
    if any(s["kind"] not in tables["steps"] or s["team"] not in tables["teams"] for s in steps):
        raise AutomationError("Choose each step from the list.")
    workflow = "auto_" + hashlib.sha256(f"{name.lower()}:{k.clock.now_iso()}".encode()).hexdigest()[:10]
    text = yaml.safe_dump({"workflow": workflow, "version": 1, "service_line": "automations", "description": f"{name}. {tables['events'][event]}. Set up by clicking.",
                           "principal": f"agent:{workflow}", "inputs": {"event_number": {"type": "integer"}},
                           "metrics": {"budget_inr_per_run": 0.05, "target_automation_rate": 0.9},
                           "steps": [_step(n, s["kind"], s["words"], s["team"], workflow) for n, s in enumerate(steps, start=1)]}, sort_keys=False, allow_unicode=True, width=1000)
    return name, event, steps, workflow, text


def check(k: Any, user: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    """What would be written, and what the checks say. Nothing is saved."""
    _ready(k)
    text = _clicked(k, user, body)[4]
    return {**workflow_files.check(k, text)[1], "yaml": text}


def make(k: Any, user: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    _ready(k)
    with _lock:
        name, event, steps, workflow, text = _clicked(k, user, body)
        only_for = _conditions(k, user, body)
        live = workflow_files.make_live(k, workflow, text, current=0)
        if not live["ok"]:
            raise AutomationError(f"The checks refused it: {live['reason']}")
        last = k.store.one("SELECT MAX(seq) AS n FROM lifecycle_events")["n"] or 0
        with k.store.tx() as conn:
            conn.execute("INSERT INTO automations (id, name, event, steps, user_id, by_name, last_seq, at) VALUES (?,?,?,?,?,?,?,?)",
                         (workflow, name, event, dumps(steps), user["id"], user["name"], last, k.clock.now_iso()))
            conn.execute("INSERT INTO automation_conditions VALUES (?,?)", (workflow, dumps(only_for)))
        _log(k, user, "made", workflow)
    return page(k, user)


def switch(k: Any, user: dict[str, Any], automation_id: str, on: bool) -> dict[str, Any]:
    """Turning it on again starts from now: what happened while it was off stays untouched."""
    _ready(k)
    _check(k, user)
    with _lock:
        if not k.store.one("SELECT 1 AS x FROM automations WHERE id=?", (automation_id,)):
            raise AutomationError("There is no automation like that.", 404)
        last = k.store.one("SELECT MAX(seq) AS n FROM lifecycle_events")["n"] or 0
        with k.store.tx() as conn:
            conn.execute("UPDATE automations SET is_on=?, last_seq=CASE WHEN is_on=0 THEN ? ELSE last_seq END WHERE id=?", (int(on), last, automation_id))
        _log(k, user, "turned_on" if on else "turned_off", automation_id)
    return page(k, user)


def _only_for(k: Any, automation_id: str) -> dict[str, list[str]]:
    row = k.store.one("SELECT only_for FROM automation_conditions WHERE id=?", (automation_id,))
    return loads(row["only_for"], {}) if row else {}


def start_due(k: Any) -> int:
    """Start a run for each new event. The place is saved after each start, so a crash repeats at most one run, with the same keys."""
    _ready(k)
    started = 0
    with _lock:
        makers = {u["id"] for u in k.users() if set(u["roles"]) & set(_pack(k).tables["makers"]["roles"])}
        for a in k.store.query("SELECT * FROM automations WHERE is_on=1"):
            if a["user_id"] not in makers:                                  # whoever set it up no longer may
                continue
            only_for = _only_for(k, a["id"])
            for e in k.store.query("SELECT seq, person_id FROM lifecycle_events WHERE event=? AND seq>? ORDER BY seq LIMIT 50", (a["event"], a["last_seq"])):
                person = k.sor.person(e["person_id"])
                if person and person["kind"] == "employee" and _fits(person, only_for):
                    k.orchestrator.start(a["id"], subject_id=person["id"], principal=k.principal(a["user_id"]), inputs={"event_number": e["seq"]}, channel="automation")
                    started += 1
                with k.store.tx() as conn:
                    conn.execute("UPDATE automations SET last_seq=? WHERE id=?", (e["seq"], a["id"]))
    return started


def _systems(k: Any) -> list[dict[str, Any]]:
    """Every system the platform can reach, what it may do there, and how its calls have gone."""
    calls: dict[str, dict[str, int]] = {}
    for r in k.store.query("SELECT connector, status, COUNT(*) AS n FROM outbox GROUP BY connector, status"):
        calls.setdefault(r["connector"], {})[r["status"]] = r["n"]
    used: dict[str, set[str]] = {}
    for wf in k.registry.latest_workflows():
        for step in wf.steps:
            if step.connector:
                used.setdefault(step.connector, set()).add(wf.name)
    out = []
    for name, connector in sorted(k.registry.connectors.items()):
        m, done = connector.manifest, calls.get(name, {})
        out.append({"name": name, "about": " ".join(m.description.split()), "state": k.breaker.state(name)["state"], "calls": sum(done.values()),
                    "failed": sum(n for status, n in done.items() if status in ("failed", "dead")), "used_by": sorted(used.get(name, ())),
                    "actions": [{"name": a, "changes": s.side_effect, "undo": s.compensation, "final": s.irreversible} for a, s in m.actions.items()]})
    return out


def _parts(k: Any) -> list[dict[str, Any]]:
    people = [p for p in dims.employees(k) if dims.status_of(p) == "active"]
    return [{"id": part, "label": label, "choices": [{"id": v, "name": dims.label_of(part, v)} for v in sorted({dims.dimension_of(p, part) for p in people} - {None, ""})]}
            for part, label in _pack(k).tables["only_for"].items()]


def page(k: Any, user: dict[str, Any]) -> dict[str, Any]:
    _ready(k)
    _check(k, user)
    tables, rows = _pack(k).tables, []
    for a in k.store.query("SELECT * FROM automations ORDER BY rowid DESC"):
        runs = k.store.query("SELECT id, subject, status, created_at FROM workflow_runs WHERE workflow=? ORDER BY created_at DESC, id DESC", (a["id"],))
        rows.append({"id": a["id"], "name": a["name"], "event": tables["events"].get(a["event"], a["event"]), "by_name": a["by_name"], "on": bool(a["is_on"]), "only_for": _words(_only_for(k, a["id"])), "runs": len(runs),
                     "steps": [{**s, "label": tables["steps"][s["kind"]]["label"], "team": tables["teams"].get(s["team"])} for s in loads(a["steps"], [])],
                     "last": [{"id": r["id"], "who": k.sor.person(r["subject"])["display_name"], "state": r["status"], "at": r["created_at"]} for r in runs[:3]]})
    return {"policy": _pack(k).ref, "automations": rows, "ready_made": list(tables["ready_made"].values()), "events": tables["events"], "steps": tables["steps"], "teams": tables["teams"], "parts": _parts(k), "people": [{"id": p["id"], "name": p["display_name"]} for p in sorted(dims.employees(k), key=lambda p: p["display_name"]) if dims.status_of(p) == "active"], "limits": tables["limits"], "systems": _systems(k)}
