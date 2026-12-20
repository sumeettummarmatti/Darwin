"""Career development: paths, skills (self-declared, manager-confirmed), rule-decided readiness, internal openings,
and "I'm interested" → the manager decides (career.approve_move, reserved) → HR processes.

* Paths, minimum months, required skills, which skill statuses count, readiness bands and fallback openings:
  policies/career.v1.yaml. Readiness is the pack's verdict (CR-006/CR-007). This file only counts which of the
  pack's required skills the person does not yet have confirmed, and how many whole months they have been in role.
* The AI (workflow career_explain) writes a friendly explanation and a learning suggestion for the verdict. It is
  cached per verdict, so opening the page again is not another model call.
* Internal openings are the recruitment module's published jobs when there are any, else the pack's list.
* A request is a workflow run (career_move) keyed by the client's idempotency key, so a retried click opens one.

The leading underscore keeps the route loader from treating this file as a route module.
"""
from __future__ import annotations

import hashlib
import threading
from datetime import date
from typing import Any

from core import org
from core.audit import AuditEntry
from core.queue import QueueError
from core.types import Principal, ProposedAction

PACK = "career"
SCHEMA = [
    """CREATE TABLE IF NOT EXISTS career_skills (
        person_id TEXT NOT NULL, skill TEXT NOT NULL, status TEXT NOT NULL, declared_at TEXT NOT NULL,
        confirmed_by TEXT, confirmed_at TEXT, PRIMARY KEY (person_id, skill)
    )""",
    """CREATE TABLE IF NOT EXISTS career_skill_levels (
        person_id TEXT NOT NULL, skill TEXT NOT NULL, level INTEGER NOT NULL, learned TEXT NOT NULL, PRIMARY KEY (person_id, skill)
    )""",
    """CREATE TABLE IF NOT EXISTS career_requests (
        id TEXT PRIMARY KEY, idem_key TEXT NOT NULL UNIQUE, run_id TEXT, person_id TEXT NOT NULL, target_step TEXT NOT NULL,
        target_title TEXT NOT NULL, opening_id TEXT NOT NULL, created_at TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS career_explanations (
        cache_key TEXT PRIMARY KEY, explanation TEXT NOT NULL, suggestion TEXT NOT NULL, run_id TEXT
    )""",
]
_lock = threading.Lock()


class CareerError(Exception):
    def __init__(self, message: str, status: int = 400, why: dict[str, Any] | None = None):
        super().__init__(message)
        self.status = status
        self.why = why or {}


def pack(k: Any) -> Any:
    return k.registry.pack(PACK, k.clock.today())


def _ensure(k: Any) -> None:
    with k.store.tx() as conn:
        for sql in SCHEMA:
            conn.execute(sql)


def _me(k: Any, user: dict[str, Any]) -> str:
    person = org.person_for_user(k, user)
    if not person:
        raise CareerError("Career pages are for people with an employee record.", 403)
    return person


def _skill_label(k: Any, code: str) -> str:
    return (pack(k).tables["skills"].get(code) or {}).get("label", code)


def _months_between(start: str, today: str) -> int:
    a, b = date.fromisoformat(start[:10]), date.fromisoformat(today)
    return max((b.year - a.year) * 12 + (b.month - a.month) - (1 if b.day < a.day else 0), 0)


def skills_of(k: Any, person_id: str) -> list[dict[str, Any]]:
    _ensure(k)
    rows = k.store.query("SELECT * FROM career_skills WHERE person_id=? ORDER BY skill", (person_id,))
    said = {r["skill"]: r for r in k.store.query("SELECT * FROM career_skill_levels WHERE person_id=?", (person_id,))}
    none = {"level": pack(k).tables["level_if_none"]["default"], "learned": ""}
    return [{**r, "label": _skill_label(k, r["skill"]), **{f: said.get(r["skill"], none)[f] for f in ("level", "learned")},
             "counts": bool(pack(k).evaluate({"skill_status": r["status"]}).outputs.get("skill_counts"))} for r in rows]


# ── where someone stands (rules) ────────────────────────────────────────────────

def standing(k: Any, person_id: str, actor: str, target_step: str | None = None) -> dict[str, Any]:
    """The rule verdict for the next step (or a named step, for an opening)."""
    person = k.sor.person(person_id) or {}
    attrs = person.get("attrs") or {}
    title = attrs.get("role_title") or ""
    since = attrs.get("role_since") or attrs.get("start_date") or attrs.get("date_of_joining") or k.clock.today()
    months = _months_between(since, k.clock.today())
    p = pack(k)
    base = p.evaluate({"current_title": title}).outputs
    target = target_step or base.get("next_step")
    skills = skills_of(k, person_id)
    enough = {s["skill"]: p.evaluate({"skill_status": s["status"], "skill_level": s["level"], "target_step": target}).outputs["enough"] for s in skills} if target else {}
    counted = {s for s, yes in enough.items() if yes}
    if not target:
        return {"title": title, "on_a_path": base.get("on_a_path"), "next": None, "skills": skills, "months_in_role": months,
                "label": "You are at the top of this path." if base.get("on_a_path") else
                         "No career path is set up for your role yet. HR can add one to the career policy."}
    required = (p.tables["steps"].get(target) or {}).get("skills") or []
    missing = [s for s in required if s not in counted]              # a count over the pack's own list
    # The verdict for the named target: the pack judges the move from the step just below it.
    below_title = title if target == base.get("next_step") else next(
        (t for t, step in p.tables["title_to_step"].items() if (p.tables["steps"].get(step) or {}).get("next") == target), title)
    d = k.pdp.evaluate(PACK, {"current_title": below_title, "months_in_role": months, "missing_skills": len(missing)}, actor=actor)
    out = d.outputs
    target_title = p.tables["steps"][target]["title"]
    if out.get("readiness") == "ready":
        label = f"Ready for {target_title}"
    elif out.get("months_short"):
        label = f"{out['months_short']} more month{'s' if out['months_short'] != 1 else ''} in role before {target_title}"
    else:
        label = f"{len(missing)} skill{'s' if len(missing) != 1 else ''} away from {target_title}"
    return {"title": title, "on_a_path": True, "months_in_role": months, "skills": skills,
            "next": {"step": target, "title": target_title, "min_months": out.get("min_months"),
                     "required": [{"skill": s, "label": _skill_label(k, s), "have": s in counted,
                                  "level": next((h["level"] for h in skills if h["skill"] == s and h["counts"]), 0)} for s in required],
                     "level_needed": p.evaluate({"target_step": target}).outputs["level_needed"]},
            "readiness": out.get("readiness"), "eligible": out.get("eligible"), "months_short": out.get("months_short"),
            "missing": [_skill_label(k, s) for s in missing], "label": label,
            "rule": {"pack": d.pack_ref, "rule_ids": d.rule_ids}}


def explain(k: Any, user_id: str, s: dict[str, Any]) -> dict[str, Any] | None:
    """The AI's friendly words for the verdict, cached per verdict. None if the run did not finish."""
    if not s.get("next"):
        return None
    confirmed = [x["label"] for x in s["skills"] if x["counts"]]
    inputs = {"current_title": s["title"], "target_title": s["next"]["title"], "readiness": s["readiness"],
              "months_short": int(s.get("months_short") or 0), "missing_skills": s["missing"], "confirmed_skills": confirmed}
    key = hashlib.sha256(repr(sorted(inputs.items())).encode()).hexdigest()
    _ensure(k)
    cached = k.store.one("SELECT * FROM career_explanations WHERE cache_key=?", (key,))
    if cached:
        return {"explanation": cached["explanation"], "suggestion": cached["suggestion"], "cached": True}
    run_id = k.orchestrator.start("career_explain", subject_id=None, principal=k.principal(user_id), inputs=inputs)
    step = k.orchestrator.steps(run_id)["explain"]
    if step["status"] != "done":
        return None
    out = step["outputs"] or {}
    with k.store.tx() as conn:
        conn.execute("INSERT OR IGNORE INTO career_explanations (cache_key, explanation, suggestion, run_id) VALUES (?,?,?,?)",
                     (key, out.get("explanation") or "", out.get("learning_suggestion") or "", run_id))
    return {"explanation": out.get("explanation") or "", "suggestion": out.get("learning_suggestion") or "", "cached": False}


def openings(k: Any) -> list[dict[str, Any]]:
    """The recruitment module's published jobs if it has any; otherwise the pack's list."""
    p = pack(k)
    try:
        from apps.api.routes import _recruitment_service as recruitment
        jobs = recruitment.published_jobs(k)
    except Exception:          # recruitment absent or not seeded: fall back to the pack's list
        jobs = []
    if jobs:
        return [{"id": j["job_id"] or j["requisition_id"], "title": j["title"], "location": j["location"], "source": "recruitment",
                 "step": p.tables["title_to_step"].get(j["title"])} for j in jobs]
    return [{"id": oid, "title": o["title"], "location": o["location"], "source": "career policy", "step": o["step"]}
            for oid, o in p.tables["openings"].items()]


# ── the employee ────────────────────────────────────────────────────────────────

def my_career(k: Any, user: dict[str, Any]) -> dict[str, Any]:
    person = _me(k, user)
    s = standing(k, person, f"human:{user['id']}")
    return {"standing": s, "ai": explain(k, user["id"], s), "openings": openings(k), "requests": requests_of(k, person),
            "skill_choices": [{"skill": c, "label": v["label"]} for c, v in pack(k).tables["skills"].items()],
            "levels": pack(k).tables["levels"], "policy": pack(k).ref}


def _level(k: Any, level: Any) -> int:
    ruled = pack(k).evaluate({"skill_level": level if isinstance(level, int) else 0})
    if not ruled.ok:
        raise CareerError(f"{ruled.error[0].upper()}{ruled.error[1:]} (rule {ruled.error_rule}).", 422)
    return level


def declare_skill(k: Any, user: dict[str, Any], skill: str, level: Any = None, learned: str = "") -> dict[str, Any]:
    person = _me(k, user)
    if skill not in pack(k).tables["skills"]:
        raise CareerError("Choose a skill from the list.", 422)
    _ensure(k)
    level = _level(k, level if level is not None else pack(k).tables["level_if_none"]["default"])
    with k.store.tx() as conn:            # declaring twice changes nothing; a confirmed skill stays confirmed
        conn.execute("INSERT OR IGNORE INTO career_skills (person_id, skill, status, declared_at) VALUES (?,?,?,?)",
                     (person, skill, "declared", k.clock.now_iso()))
        conn.execute("INSERT OR IGNORE INTO career_skill_levels VALUES (?,?,?,?)", (person, skill, level, learned.strip()[:120]))
    k.audit.append(AuditEntry(actor=f"human:{user['id']}", action="career.skill.declared", kind="human", outcome="ok",
                              inputs={"person": person, "skill": skill}, policy_versions=[pack(k).ref]))
    return {"skills": skills_of(k, person)}


def _require_manager(k: Any, user: dict[str, Any], person_id: str) -> None:
    me = org.person_for_user(k, user)
    if not me or org.manager_of(k, person_id) != me:
        raise CareerError("Only this person's reporting manager can do that.", 403)


def confirm_skill(k: Any, user: dict[str, Any], person_id: str, skill: str, level: Any = None) -> dict[str, Any]:
    _require_manager(k, user, person_id)
    _ensure(k)
    row = next((s for s in skills_of(k, person_id) if s["skill"] == skill), None)
    if not row:
        raise CareerError("They have not added that skill yet.", 404)
    level = _level(k, level if level is not None else row["level"])
    if row["status"] != "confirmed" or level != row["level"]:
        with k.store.tx() as conn:
            conn.execute("INSERT OR REPLACE INTO career_skill_levels VALUES (?,?,?,?)", (person_id, skill, level, row["learned"]))
            conn.execute("UPDATE career_skills SET status='confirmed', confirmed_by=?, confirmed_at=? WHERE person_id=? AND skill=?",
                         (user["name"], k.clock.now_iso(), person_id, skill))
        k.audit.append(AuditEntry(actor=f"human:{user['id']}", action="career.skill.confirmed", kind="human", outcome="ok",
                                  inputs={"person": person_id, "skill": skill, "level": level}, policy_versions=[pack(k).ref], rule_ids=["CR-008"]))
    return {"skills": skills_of(k, person_id)}


# ── "I'm interested" ────────────────────────────────────────────────────────────

def interested(k: Any, user: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    """Same idempotency key ⇒ the same request, however many times it is sent."""
    person = _me(k, user)
    opening_id = str(body.get("opening_id") or "")
    p = pack(k)
    if opening_id:
        opening = next((o for o in openings(k) if o["id"] == opening_id), None)
        if not opening:
            raise CareerError("That opening is no longer listed.", 404)
        target = opening["step"]
        if not target:
            raise CareerError("That opening is not on a career path yet; ask HR to add its title to the career policy.", 422)
    else:
        target = standing(k, person, f"human:{user['id']}")["next"]
        target = target["step"] if target else None
        if not target:
            raise CareerError("There is no next role on your path to ask for.", 422)
    key = str(body.get("idempotency_key") or "") or f"career:{person}:{target}:{opening_id}"
    with _lock:
        _ensure(k)
        row = k.store.one("SELECT * FROM career_requests WHERE idem_key=?", (key,))
        if row is None:
            count = k.store.one("SELECT COUNT(*) AS n FROM career_requests")["n"]
            row = {"id": f"CAR-{1001 + count}", "idem_key": key, "run_id": None, "person_id": person, "target_step": target,
                   "target_title": p.tables["steps"][target]["title"], "opening_id": opening_id, "created_at": k.clock.now_iso()}
            with k.store.tx() as conn:
                conn.execute("INSERT INTO career_requests (id, idem_key, run_id, person_id, target_step, target_title, opening_id, created_at) "
                             "VALUES (?,?,?,?,?,?,?,?)", tuple(row.values()))
        if row["run_id"] is None:              # first time, or a retry after a crash between saving and starting
            s = standing(k, person, f"human:{user['id']}", target)
            title = (k.sor.person(person) or {}).get("attrs", {}).get("role_title") or ""
            run_id = k.orchestrator.start("career_move", subject_id=person, principal=k.principal(user["id"]), inputs={
                "request_id": row["id"], "person_id": person, "current_title": title, "target_step": target,
                "target_title": row["target_title"], "opening_id": opening_id, "months_in_role": s["months_in_role"],
                "missing_skills": len(s.get("missing") or [])})
            with k.store.tx() as conn:
                conn.execute("UPDATE career_requests SET run_id=? WHERE id=?", (run_id, row["id"]))
            row = {**row, "run_id": run_id}
    return request_view(k, row)


def request_view(k: Any, row: dict[str, Any]) -> dict[str, Any]:
    steps = k.orchestrator.steps(row["run_id"]) if row["run_id"] else {}
    item = k.queue.open_for_step(row["run_id"], "approve") if row["run_id"] else None
    hr_item = k.queue.open_for_step(row["run_id"], "hr_process") if row["run_id"] else None
    status = {s: v["status"] for s, v in steps.items()}
    if status.get("approve") == "rejected":
        state, label = "declined", "Your manager did not support this move for now"
    elif status.get("hr_process") == "done":
        state, label = "done", "Move processed by HR"
    elif hr_item or status.get("record_move") == "done":
        state, label = "approved", "Supported by your manager; HR is processing it"
    elif item:
        state, label = "waiting", "Waiting for your manager"
    else:
        state, label = "in_progress", "Being prepared"
    readiness = ((steps.get("readiness") or {}).get("outputs") or {})
    person = k.sor.person(row["person_id"]) or {}
    return {"id": row["id"], "person": person.get("display_name"), "person_id": row["person_id"], "target_title": row["target_title"],
            "opening_id": row["opening_id"] or None, "requested_at": row["created_at"], "state": state, "state_label": label,
            "readiness": readiness.get("readiness"), "run_id": row["run_id"],
            "task": {"id": item["id"], "context_hash": item["context_hash"], "question": item["question"]} if item else None}


def requests_of(k: Any, person_id: str) -> list[dict[str, Any]]:
    _ensure(k)
    return [request_view(k, r) for r in k.store.query("SELECT * FROM career_requests WHERE person_id=? ORDER BY id", (person_id,))]


# ── the manager ─────────────────────────────────────────────────────────────────

def team(k: Any, user: dict[str, Any]) -> dict[str, Any]:
    me = org.person_for_user(k, user)
    if not me:
        return {"people": []}
    people = []
    for pid in org.reports_of(k, me):
        person = k.sor.person(pid) or {}
        s = standing(k, pid, f"human:{user['id']}")
        people.append({"person_id": pid, "name": person.get("display_name"), "title": s["title"], "label": s["label"],
                       "skills": s["skills"], "requests": requests_of(k, pid)})
    return {"people": people, "levels": pack(k).tables["levels"]}


def decide(k: Any, user: dict[str, Any], request_id: str, decision: str, context_hash: str, note: str = "") -> dict[str, Any]:
    """The reporting manager decides. The queue checks the role; this checks it is THIS person's manager."""
    _ensure(k)
    row = k.store.one("SELECT * FROM career_requests WHERE id=?", (request_id,))
    if not row or not row["run_id"]:
        raise CareerError(f"No career request {request_id}.", 404)
    _require_manager(k, user, row["person_id"])
    item = k.queue.open_for_step(row["run_id"], "approve")
    if item is None:
        raise CareerError("This request has already been decided.", 409)
    try:
        k.decide(item["id"], user["id"], decision, context_hash=context_hash, note=note)
    except QueueError as exc:
        raise CareerError(str(exc), exc.status) from exc
    return request_view(k, row)


def ask_ai_to_approve(k: Any, user: dict[str, Any], request_id: str) -> dict[str, Any]:
    """Governance demo: the AI is asked to approve the move. The kernel refuses twice over and logs both."""
    _ensure(k)
    row = k.store.one("SELECT * FROM career_requests WHERE id=?", (request_id,))
    if not row or not row["run_id"]:
        raise CareerError(f"No career request {request_id}.", 404)
    agent = Principal(id="agent:career_move@v1", kind="agent", name="career agent", on_behalf_of=k.principal(user["id"]))
    result = k.executor.submit(ProposedAction(action="career.approve_move", args={"request": request_id}, idem_key=f"ai-approve:{request_id}",
                                              run_id=row["run_id"], workflow="career_move", skill="career"), agent, None)
    queue_refusal = None
    item = k.queue.open_for_step(row["run_id"], "approve")
    if item:
        try:
            k.queue.decide(item["id"], agent, "approve", context_hash_seen=item["context_hash"])
        except QueueError as exc:
            queue_refusal = {"status": exc.status, "reason": str(exc)}
    return {"refused": result.outcome == "refused", "status": result.status, "reason": result.reason,
            "policy_versions": result.policy_versions, "queue_refusal": queue_refusal}
