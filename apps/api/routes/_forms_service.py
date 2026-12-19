"""Forms: HR makes a form without code, people fill it in, a person approves, and a team acts on it.

* What a form may ask and who may approve: policies/forms. A published form is never edited, only closed, so an answer
  always sits beside the question that was asked.
* With an approver, a sent form is a run of `form_request`; without one it is recorded through the kernel straight away.
* The answers are shown to the sender, the approver and the team. They are never written to the history log.
"""
from __future__ import annotations

import re
import threading
from datetime import date
from typing import Any

from apps.api.routes._kernel_record import acting, NotRecorded, record_own
from apps.api.routes._private_words import sounds_private
from core import org
from core.db import dumps, loads

SCHEMA = ("""CREATE TABLE IF NOT EXISTS forms (id TEXT PRIMARY KEY, title TEXT NOT NULL, questions TEXT NOT NULL, approver TEXT NOT NULL, team TEXT NOT NULL,
             made_by TEXT NOT NULL, at TEXT NOT NULL, closed_at TEXT)""",
          """CREATE TABLE IF NOT EXISTS form_answers (id TEXT PRIMARY KEY, idem_key TEXT NOT NULL UNIQUE, form_id TEXT NOT NULL, person_id TEXT NOT NULL,
             answers TEXT NOT NULL, run_id TEXT, at TEXT NOT NULL, sent INTEGER NOT NULL DEFAULT 0, done_at TEXT, done_by TEXT)""")
_lock = threading.Lock()


class FormError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _pack(k: Any) -> Any:
    return k.registry.pack("forms", k.clock.today())


def _ready(k: Any) -> None:
    with k.store.tx() as conn:
        for statement in SCHEMA:
            conn.execute(statement)


def _can_make(k: Any, user: dict[str, Any]) -> bool:
    return bool(set(user["roles"]) & set(_pack(k).tables["makers"]["roles"]))


def _check(k: Any, user: dict[str, Any], facts: dict[str, Any]) -> None:
    ruled = k.pdp.evaluate("forms", facts, actor=f"human:{user['id']}")
    if not ruled.ok:
        raise FormError(f"{ruled.error[0].upper()}{ruled.error[1:]} (rule {ruled.error_rule}).", 422)


def _record(k: Any, user: dict[str, Any], event: str, key: str, **payload: Any) -> None:
    try:
        record_own(k, user, event, payload, key)
    except NotRecorded as exc:
        raise FormError(str(exc), 409) from None


def _state(k: Any, row: dict[str, Any]) -> str:
    if row["done_at"]:
        return "done"
    if not row["run_id"]:
        return "with_team"
    steps = k.orchestrator.steps(row["run_id"])
    states = [steps.get(s, {}).get("status") for s in ("manager", "hr")]
    return "turned_down" if "rejected" in states else "with_team" if "done" in states else "waiting"


def _view(k: Any, row: dict[str, Any], forms: dict[str, Any]) -> dict[str, Any]:
    form, answers = forms[row["form_id"]], loads(row["answers"], [])
    return {"id": row["id"], "title": form["title"], "name": k.sor.person(row["person_id"])["display_name"], "at": row["at"], "state": _state(k, row),
            "answers": [{"question": q["label"], "answer": a} for q, a in zip(form["questions"], answers) if a not in ("", None)]}


def page(k: Any, user: dict[str, Any]) -> dict[str, Any]:
    _ready(k)
    tables, me = _pack(k).tables, org.person_for_user(k, user)
    forms = {f["id"]: {**f, "questions": loads(f["questions"], [])} for f in k.store.query("SELECT * FROM forms ORDER BY title")}
    rows = k.store.query("SELECT * FROM form_answers WHERE sent=1 ORDER BY at DESC, rowid DESC")
    team_of = {r["id"] for r in rows if forms[r["form_id"]]["team"] in user["roles"] and _state(k, r) in ("with_team", "done")}
    mine_to_approve = [r for r in rows if _state(k, r) == "waiting" and _approves(k, user, me, forms[r["form_id"]]["approver"], r["person_id"])]
    return {"policy": _pack(k).ref, "can_make": _can_make(k, user), "kinds": tables["kinds"], "approvers": tables["approvers"], "teams": tables["teams"],
            "forms": [{**f, "approver_label": tables["approvers"][f["approver"]], "team_label": tables["teams"][f["team"]]} for f in forms.values() if not f["closed_at"]],
            "mine": [_view(k, r, forms) for r in rows if r["person_id"] == me], "to_approve": [_view(k, r, forms) for r in mine_to_approve],
            "for_team": [_view(k, r, forms) for r in rows if r["id"] in team_of]}


def _approves(k: Any, user: dict[str, Any], me: str | None, approver: str, person_id: str) -> bool:
    """Who may read the answers while they wait. The decision itself is made in Approvals, where the kernel checks again."""
    return bool(me) and me != person_id and (org.manager_of(k, person_id) == me if approver == "manager" else "hr_business_partner" in user["roles"])


def make(k: Any, user: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    title, tables = str(body.get("title") or "").strip(), _pack(k).tables
    questions = [{"label": str(q.get("label") or "").strip()[:200], "kind": str(q.get("kind") or ""), "needed": bool(q.get("needed")),
                  "choices": [str(c).strip()[:80] for c in q.get("choices") or [] if str(c).strip()] if q.get("kind") == "choice" else []} for q in body.get("questions") or []]
    words = set(re.findall(r"[a-z]+", " ".join([title, *(q["label"] for q in questions), *(c for q in questions for c in q["choices"])]).lower()))
    bad = any(not q["label"] or q["kind"] not in tables["kinds"] or (q["kind"] == "choice" and not 2 <= len(set(q["choices"])) <= tables["limits"]["most_choices"]) for q in questions)
    with _lock:
        _ready(k)
        _check(k, user, {"can_make": _can_make(k, user), "title_length": len(title), "questions": len(questions), "bad_question": bad, "asks_private": bool(words & set(tables["never_ask"]["words"])),
                         "approver": str(body.get("approver") or ""), "team": str(body.get("team") or "")})
        if k.store.one("SELECT 1 AS x FROM forms WHERE title=? AND closed_at IS NULL", (title,)):
            raise FormError("There is already an open form with that name.", 409)
        form_id = f"FORM-{k.store.one('SELECT COUNT(*) AS n FROM forms')['n'] + 1}"
        _record(k, user, "form.made", f"form:made:{form_id}", form=form_id, title=title, approver=body["approver"], team=body["team"])
        with k.store.tx() as conn:
            conn.execute("INSERT INTO forms VALUES (?,?,?,?,?,?,?,NULL)", (form_id, title, dumps(questions), body["approver"], body["team"], user["name"], k.clock.now_iso()))
    return page(k, user)


def close(k: Any, user: dict[str, Any], form_id: str) -> dict[str, Any]:
    with _lock:
        _ready(k)
        _check(k, user, {"can_make": _can_make(k, user)})
        if not k.store.one("SELECT 1 AS x FROM forms WHERE id=?", (form_id,)):
            raise FormError("That form is not here.", 404)
        _record(k, user, "form.closed", f"form:closed:{form_id}", form=form_id)
        with k.store.tx() as conn:
            conn.execute("UPDATE forms SET closed_at=? WHERE id=? AND closed_at IS NULL", (k.clock.now_iso(), form_id))
    return page(k, user)


def _fits(question: dict[str, Any], answer: str) -> bool:
    try:
        if question["kind"] == "number":
            float(answer)
        elif question["kind"] == "date":
            date.fromisoformat(answer)
    except ValueError:
        return False
    return question["kind"] not in ("choice", "yesno") or answer in (question["choices"] or ["Yes", "No"])


def send(k: Any, user: dict[str, Any], form_id: str, body: dict[str, Any]) -> dict[str, Any]:
    me, key = org.person_for_user(k, user), str(body.get("idempotency_key") or "")
    if not me or not key:
        raise FormError("Please try that again.", 422)
    with _lock:
        _ready(k)
        form = k.store.one("SELECT * FROM forms WHERE id=?", (form_id,))
        if not form:
            raise FormError("That form is not here.", 404)
        row = k.store.one("SELECT * FROM form_answers WHERE idem_key=?", (f"{me}:{key}",))
        if row and row["sent"]:
            return page(k, user)
        questions, given = loads(form["questions"], []), body.get("answers") or []
        answers = [str(given[n] if n < len(given) and given[n] is not None else "").strip()[:1000] for n in range(len(questions))]
        _check(k, user, {"open": not form["closed_at"], "missing": sum(q["needed"] and not a for q, a in zip(questions, answers)), "wrong": sum(bool(a) and not _fits(q, a) for q, a in zip(questions, answers)),
                         "private_words": any(sounds_private(k, a) for q, a in zip(questions, answers) if q["kind"] in ("text", "long") and a)})
        answer_id = row["id"] if row else f"FRM-{k.store.one('SELECT COUNT(*) AS n FROM form_answers')['n'] + 1001}"
        with k.store.tx() as conn:
            conn.execute("INSERT OR IGNORE INTO form_answers (id, idem_key, form_id, person_id, answers, at) VALUES (?,?,?,?,?,?)", (answer_id, f"{me}:{key}", form_id, me, dumps(answers), k.clock.now_iso()))
        run_id = None
        # Marked as sent only once the kernel has it, so a failure here is picked up by the next try with the same key.
        if form["approver"] == "none":
            _record(k, user, "form.sent", f"form:sent:{answer_id}", request_id=answer_id, form=form_id)
        else:
            run_id = k.orchestrator.start("form_request", subject_id=me, principal=acting(k, user, me), inputs={"request_id": answer_id, "title": form["title"], "approver": form["approver"]})
        with k.store.tx() as conn:
            conn.execute("UPDATE form_answers SET run_id=?, sent=1 WHERE id=?", (run_id, answer_id))
    return page(k, user)


def finish(k: Any, user: dict[str, Any], answer_id: str) -> dict[str, Any]:
    """The team says it has acted on an approved form."""
    with _lock:
        if answer_id not in {r["id"] for r in page(k, user)["for_team"]}:
            raise FormError("That form is not with your team.", 404)
        _record(k, user, "form.finished", f"form:finished:{answer_id}", request_id=answer_id)
        with k.store.tx() as conn:
            conn.execute("UPDATE form_answers SET done_at=?, done_by=? WHERE id=? AND done_at IS NULL", (k.clock.now_iso(), user["name"], answer_id))
    return page(k, user)
