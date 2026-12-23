"""New joiners: HR starts onboarding for many people at once; each joiner finishes a short list before day one.

* Who may start, how many, how early, and the joiner's list: policies/joiners. The work itself is the onboarding workflow.
* One person has one onboarding. Anyone who cannot be started is left out and named, with the rule; the rest still start.
* A joiner sees only their own list. Their short answers are seen by their manager and HR.
* The form in sections (emergency contact, education, last job, identity document) is seen by the joiner and HR only.
  HR checks each section or sends it back with a reason. Changing a section means it is checked again.
* The HR head can take back an accepted offer before the joining day. The onboarding is undone step by step (laptop
  released, card cancelled, account suspended, payroll closed), so the person can no longer sign in.
"""
from __future__ import annotations

import threading
from datetime import date
from typing import Any

from apps.api.routes import _files as files
from core import org
from core.audit import AuditEntry
from core.db import dumps, loads

SCHEMA = """CREATE TABLE IF NOT EXISTS joiner_answers (person_id TEXT NOT NULL, task_id TEXT NOT NULL, answer TEXT NOT NULL, at TEXT NOT NULL,
            PRIMARY KEY (person_id, task_id))"""
# state: sent, checked or sent_back
SECTIONS = """CREATE TABLE IF NOT EXISTS joiner_sections (person_id TEXT NOT NULL, section_id TEXT NOT NULL, answers TEXT NOT NULL, state TEXT NOT NULL, note TEXT,
              checked_by TEXT, at TEXT NOT NULL, PRIMARY KEY (person_id, section_id))"""
REMINDERS = "CREATE TABLE IF NOT EXISTS joiner_reminders (person_id TEXT NOT NULL, by_name TEXT NOT NULL, at TEXT NOT NULL)"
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


def _sections(k: Any, person_id: str) -> dict[str, dict[str, Any]]:
    with k.store.tx() as conn:
        conn.execute(SECTIONS), conn.execute(REMINDERS)
    return {r["section_id"]: {"answers": loads(r["answers"], {}), "state": r["state"], "note": r["note"], "checked_by": r["checked_by"], "at": r["at"]}
            for r in k.store.query("SELECT * FROM joiner_sections WHERE person_id=?", (person_id,))}


def _left(k: Any, person_id: str) -> int:
    """How much the joiner still has to do: the short list, and sections not sent or sent back."""
    tables, answers, sections = _pack(k).tables, _answers(k, person_id), _sections(k, person_id)
    return sum(t["id"] not in answers for t in tables["before_day_one"]) + sum(sections.get(s["id"], {}).get("state") in (None, "sent_back") for s in tables["sections"])


def _reminded(k: Any, person_id: str) -> dict[str, Any] | None:
    return k.store.one("SELECT by_name, at FROM joiner_reminders WHERE person_id=? ORDER BY rowid DESC LIMIT 1", (person_id,))


def _view(k: Any, person: dict[str, Any], private: bool) -> dict[str, Any]:
    """One joiner. `private` adds the sections, for the joiner and HR."""
    run, answers, attrs, days = _run(k, person["id"]), _answers(k, person["id"]), person["attrs"], _days(k, person)
    steps = list(k.orchestrator.steps(run["id"]).values()) if run else []
    ruled = _pack(k).evaluate({"days_to_joining": days, "already_started": bool(run)})
    return {"person_id": person["id"], "name": person["display_name"], "role": attrs.get("role_title"), "joins": attrs["date_of_joining"], "days": days,
            "run_id": run and run["id"], "done": sum(s["status"] in ("done", "skipped") for s in steps), "steps": len(steps),
            "with_people": sum(s["status"] == "awaiting_human" for s in steps), "blocked": None if ruled.ok else ruled.error,
            "answers": answers, "manager": _name(k, org.manager_of(k, person["id"])), "buddy": _name(k, attrs.get("buddy_id")),
            "left": _left(k, person["id"]), "reminded": _reminded(k, person["id"]), **({"sections": _sections(k, person["id"])} if private else {})}


def page(k: Any, user: dict[str, Any]) -> dict[str, Any]:
    me, rules = org.person_for_user(k, user), _pack(k)
    tasks, waiting = rules.tables["before_day_one"], _waiting(k)
    can_start = bool(set(user["roles"]) & set(rules.tables["starters"]["roles"]))
    people = [p for p in waiting if can_start or (me and org.manager_of(k, p["id"]) == me)]
    mine = next((p for p in waiting if p["id"] == me), None)
    return {"policy": rules.ref, "tasks": tasks, "most": rules.tables["limits"]["most_at_once"], "can_start": can_start,
            "can_withdraw": _may_withdraw(k, user), "unfinished": _unfinished(k) if _may_withdraw(k, user) else [],
            "sections": rules.tables["sections"],
            "joiners": [_view(k, p, private=can_start) for p in people if p["id"] != me], "mine": _view(k, mine, private=True) if mine else None}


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


def _may_withdraw(k: Any, user: dict[str, Any]) -> bool:
    return k.registry.reserved.classify("hire.withdraw_offer", "human", user["roles"]).outcome == "permit"


def _not_undone(results: list[dict[str, Any]]) -> list[str]:
    return [r["step"] for r in results if r["outcome"] not in ("ok", "done", "executed", "deduplicated")]


def _unfinished(k: Any) -> list[dict[str, Any]]:
    """Withdrawn offers where another system was down, so something it did is still in place."""
    out = []
    for run in k.store.query("SELECT id, subject, workflow, version FROM workflow_runs WHERE workflow='onboarding' AND status='compensated'"):
        person = k.sor.person(run["subject"])
        if not person or person["attrs"].get("status") != "offer_withdrawn":
            continue
        steps = k.orchestrator.steps(run["id"])
        left = [s.title or s.id for s in k.registry.workflow(run["workflow"], run["version"]).steps
                if s.kind == "connector" and s.compensation and steps[s.id]["status"] == "done"]
        if left:
            out.append({"person_id": person["id"], "name": person["display_name"], "left": left, "run_id": run["id"]})
    return out


def finish_undo(k: Any, user: dict[str, Any], person_id: str) -> dict[str, Any]:
    """Try the missing reversals again. Each keeps its first key, so nothing is undone twice."""
    if not _may_withdraw(k, user):
        raise JoinerError("Only the HR head can withdraw an accepted offer.", 403)
    with _lock:
        item = next((u for u in _unfinished(k) if u["person_id"] == person_id), None)
        if not item:
            raise JoinerError("Everything for this person is already undone.", 409)
        failed = _not_undone(k.orchestrator.compensate(item["run_id"], reason="offer withdrawn: finishing what another system missed"))
    return {**page(k, user), "failed": failed, "name": item["name"]}


def withdraw(k: Any, user: dict[str, Any], person_id: str, reason: str) -> dict[str, Any]:
    """Take back an accepted offer. A person who is no longer waiting is refused, so pressing twice undoes once."""
    actor = f"human:{user['id']}"
    if not _may_withdraw(k, user):
        k.audit.append(AuditEntry(actor=actor, action="hire.withdraw_offer", kind="reserved", outcome="refused", inputs={"person": person_id}))
        raise JoinerError("Only the HR head can withdraw an accepted offer.", 403)
    with _lock:
        person = next((p for p in _waiting(k) if p["id"] == person_id), None)
        if not person:
            raise JoinerError("This person is not waiting to join.", 409)
        ruled = k.pdp.evaluate("joiners", {"withdraw_reason_length": len(reason.strip()), "days_to_joining": _days(k, person)}, actor=actor)
        if not ruled.ok:
            raise JoinerError(f"{ruled.error.capitalize()} (rule {ruled.error_rule}).", 422)
        run = _run(k, person_id)
        undone = k.orchestrator.compensate(run["id"], reason="offer withdrawn") if run else []
        failed = _not_undone(undone)
        k.sor.update_attrs(person_id, {"status": "offer_withdrawn"}, actor, "offer withdrawn")
        k.sor.event(person_id, "hire.offer_withdrawn", {"reason": reason.strip(), "undone": [r["step"] for r in undone]}, actor)
        k.audit.append(AuditEntry(actor=actor, action="hire.withdraw_offer", kind="reserved", outcome="partial" if failed else "ok", run_id=run and run["id"],
                                  inputs={"person": person_id}, policy_versions=[_pack(k).ref], detail={"undone": undone, "failed": failed}))
    return {**page(k, user), "withdrawn": person["display_name"], "undone": len(undone) - len(failed), "failed": failed}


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


def _log(k: Any, user: dict[str, Any], move: str, person_id: str, section_id: str = "", rules: Any = None) -> None:
    """The history names the section, never what was written in it."""
    k.audit.append(AuditEntry(actor=k.principal(user["id"]).label, action=f"joiner.{move}", kind="step", outcome="ok", policy_versions=[_pack(k).ref],
                              rule_ids=rules.rule_ids if rules else [], inputs={"person_id": person_id, "section": section_id}))


def _check(k: Any, user: dict[str, Any], **facts: Any) -> Any:
    ruled = k.pdp.evaluate("joiners", facts, actor=f"human:{user['id']}")
    if not ruled.ok:
        raise JoinerError(f"{ruled.error[0].upper()}{ruled.error[1:]} (rule {ruled.error_rule}).", 422)
    return ruled


def _section(k: Any, section_id: str) -> dict[str, Any]:
    found = next((s for s in _pack(k).tables["sections"] if s["id"] == section_id), None)
    if not found:
        raise JoinerError("There is no section like that.", 404)
    return found


def _is_hr(k: Any, user: dict[str, Any]) -> bool:
    return bool(set(user["roles"]) & set(_pack(k).tables["starters"]["roles"]))


def save_section(k: Any, user: dict[str, Any], section_id: str, body: dict[str, Any]) -> dict[str, Any]:
    """The joiner sends one section. A file left out keeps the one sent before."""
    me, section = org.person_for_user(k, user), _section(k, section_id)
    if not any(p["id"] == me for p in _waiting(k)):
        raise JoinerError("This form is for people who have not started yet.", 403)
    with _lock:
        before = _sections(k, me).get(section_id, {}).get("answers", {})
        if body.get("skip") and section.get("skip"):
            answers, ruled = {"skipped": section["skip"]}, None
        else:
            given, longest = body.get("answers") or {}, _pack(k).tables["limits"]["longest_field"]
            answers = {f["id"]: " ".join(str(given.get(f["id"]) or "").split())[:longest] for f in section["fields"] if f["kind"] != "file"}
            for f in section["fields"]:
                if f["kind"] == "choice" and answers[f["id"]] not in f["options"]:
                    answers[f["id"]] = ""
            upload = next((f["id"] for f in section["fields"] if f["kind"] == "file"), None)
            new_file = body["file"] if upload and isinstance(body.get("file"), dict) else None
            facts: dict[str, Any] = {"missing": sum(not v for v in answers.values()) + bool(upload and not new_file and not before.get(upload))}
            for f in section["fields"]:
                value = answers.get(f["id"]) or ""
                if f["kind"] == "phone" and value:
                    facts["phone_digits"] = sum(c.isdigit() for c in value.removeprefix("+91"))
                if f["kind"] == "year" and value:
                    facts |= {"year": int(value) if value.isdecimal() else 0, "this_year": int(k.clock.today()[:4])}
            ruled = _check(k, user, **facts)
            if upload:
                try:
                    answers[upload] = files.keep(k, me, new_file, "document", files.DOCUMENTS) if new_file else before[upload]
                except files.FileRefused as exc:
                    raise JoinerError(str(exc), exc.status) from None
        with k.store.tx() as conn:
            conn.execute("""INSERT INTO joiner_sections (person_id, section_id, answers, state, at) VALUES (?,?,?,'sent',?)
                            ON CONFLICT (person_id, section_id) DO UPDATE SET answers=excluded.answers, state='sent', note=NULL, checked_by=NULL, at=excluded.at""",
                         (me, section_id, dumps(answers), k.clock.now_iso()))
        _log(k, user, "section_sent", me, section_id, ruled)
    return page(k, user)


def check_section(k: Any, user: dict[str, Any], person_id: str, section_id: str, body: dict[str, Any]) -> dict[str, Any]:
    """HR says a section is right, or sends it back with a reason. `at` is the version HR was looking at."""
    if not _is_hr(k, user):
        raise JoinerError("HR checks these.", 403)
    _section(k, section_id)
    right, note = body.get("right") is True, str(body.get("note") or "").strip()[:300]
    with _lock:
        row = _sections(k, person_id).get(section_id)
        if not row:
            raise JoinerError("They have not sent that section yet.", 404)
        if row["at"] != body.get("at"):
            raise JoinerError("They changed this since you opened it. Look again first.", 409)
        ruled = None if right else _check(k, user, reason_length=len(note))
        with k.store.tx() as conn:
            conn.execute("UPDATE joiner_sections SET state=?, note=?, checked_by=? WHERE person_id=? AND section_id=?",
                         ("checked" if right else "sent_back", None if right else note, user["name"], person_id, section_id))
        _log(k, user, "section_checked" if right else "section_sent_back", person_id, section_id, ruled)
    return page(k, user)


def remind(k: Any, user: dict[str, Any], person_id: str) -> dict[str, Any]:
    """A reminder shows at the top of the joiner's page."""
    if not _is_hr(k, user):
        raise JoinerError("HR sends reminders.", 403)
    if not any(p["id"] == person_id for p in _waiting(k)):
        raise JoinerError("They are not waiting to join.", 404)
    with _lock:
        left, last = _left(k, person_id), _reminded(k, person_id)
        since = (date.fromisoformat(k.clock.today()) - date.fromisoformat(last["at"][:10])).days if last else None
        ruled = _check(k, user, left_to_do=left, days_since_reminder=since)
        with k.store.tx() as conn:
            conn.execute("INSERT INTO joiner_reminders VALUES (?,?,?)", (person_id, user["name"], k.clock.now_iso()))
        _log(k, user, "reminded", person_id, rules=ruled)
    return page(k, user)


def document(k: Any, user: dict[str, Any], person_id: str) -> tuple[str, str, bytes]:
    """The identity document, for the joiner and HR."""
    file = _sections(k, person_id).get("identity", {}).get("answers", {}).get("file") if _is_hr(k, user) or org.person_for_user(k, user) == person_id else None
    if not file:
        raise JoinerError("There is no document like that for you to see.", 404)
    _log(k, user, "document_opened", person_id, "identity")
    return files.fetch(k, file["id"])
