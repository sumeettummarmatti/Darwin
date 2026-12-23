"""Recruitment module logic, shared by the API routes, the seed and the tests.

Nothing here decides. It starts workflow runs, reads their state, and hands a person's choice to the kernel:
shortlisting is a person's task; rejecting, the final decision, approving and extending an offer are reserved
decisions the kernel checks by role. Rules (stages, SLAs, knockouts, scores, rounds, slots, pay bands) come from
policies/recruitment.v1.yaml.

Candidates are not users. They act on their own application page with an access code; their tasks are addressed
to them (`assignee_person`), so no member of staff can answer them, and staff tasks cannot be answered by them.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import date
from typing import Any

from apps.api.routes._money import rupees
from core.connectors_sdk import TransportError
from core.audit import AuditEntry
from core.db import dumps, loads
from core.queue import QueueError
from core.types import Principal, ProposedAction

PACK = "recruitment"
REQ_WORKFLOW, APP_WORKFLOW, MOVE_WORKFLOW = "recruitment_requisition", "recruitment", "recruitment_reschedule"
STAFF_ROLES = {"talent_acquisition_lead", "hiring_manager", "dept_head", "finance_controller", "hr_head",
               "hr_business_partner", "reporting_manager"}
RAISE_ROLES = {"hiring_manager", "talent_acquisition_lead", "hr_head", "hr_business_partner"}
SYNTHETIC_EMAIL_DOMAINS = ("example.net", "example.com", "example.org", ".example")
ENDED = ("closed", "cancelled", "compensated", "failed")
HEADCOUNT_EVENT = "requisition.requested"      # recorded once per approved request by workforce planning

SCHEMA = """
CREATE TABLE IF NOT EXISTS recruitment_requisitions (
    id TEXT PRIMARY KEY, job_id TEXT NOT NULL UNIQUE, run_id TEXT NOT NULL, role TEXT NOT NULL, grade TEXT NOT NULL,
    headcount INTEGER NOT NULL, hiring_manager TEXT NOT NULL, panel TEXT NOT NULL, raised_by TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS recruitment_applications (
    id TEXT PRIMARY KEY, job_id TEXT NOT NULL, email_key TEXT NOT NULL, run_id TEXT, access_code TEXT NOT NULL,
    created_at TEXT NOT NULL, UNIQUE(job_id, email_key)
);
CREATE TABLE IF NOT EXISTS recruitment_feedback (
    application_id TEXT NOT NULL, round TEXT NOT NULL, by_user TEXT NOT NULL, competencies TEXT NOT NULL,
    comments TEXT NOT NULL, at TEXT NOT NULL, PRIMARY KEY (application_id, round)
);
CREATE TABLE IF NOT EXISTS recruitment_reschedules (
    application_id TEXT NOT NULL, attempt INTEGER NOT NULL, run_id TEXT NOT NULL, reason TEXT, by_user TEXT NOT NULL,
    at TEXT NOT NULL, PRIMARY KEY (application_id, attempt)
);
CREATE TABLE IF NOT EXISTS recruitment_headcount_links (  -- one requisition per approved headcount request, ever
    request_id TEXT PRIMARY KEY, requisition_id TEXT NOT NULL UNIQUE, at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS recruitment_handoffs (       -- one onboarding per accepted offer, ever
    application_id TEXT PRIMARY KEY, employee_id TEXT NOT NULL, onboarding_run_id TEXT, at TEXT NOT NULL
);
"""

STAGE_ORDER = ["applied", "screened", "shortlisted", "interview", "offer", "hired", "closed"]
REQ_STAGES = {"check_requisition": "Checking the rules", "approve_headcount": "Waiting for headcount approval",
              "draft_post": "AI is drafting the post", "screen_questions": "AI is drafting the post",
              "publish_post": "Ready to publish", "notify_hiring_manager": "Publishing"}
ROLE_NAMES = {"talent_acquisition_lead": "Talent acquisition", "hiring_manager": "Hiring manager", "dept_head": "Department head",
              "finance_controller": "Finance", "hr_head": "HR Head", "hr_business_partner": "HR business partner",
              "reporting_manager": "Interviewer", "candidate": "You"}
DECISION_NAMES = {"headcount.approve": "Headcount approved", "hire.reject_candidate": "Rejection confirmed",
                  "hire.final_decision": "Hiring decision", "hire.offer_approve": "Offer approved",
                  "hire.extend_offer": "Offer extended", "shortlist": "Shortlisting", "publish_job_post": "Job post published",
                  "draft_offer": "Offer drafted", "panel_feedback": "Panel feedback complete",
                  "screening_chat": "Screening questions answered", "pick_slot": "Interview time picked",
                  "offer_response": "Offer answered"}


class RecruitmentError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


# ── storage and small helpers ────────────────────────────────────────────────────

def ensure_tables(k: Any) -> None:
    with k.store.tx() as conn:
        for statement in SCHEMA.split(";"):
            if statement.strip():
                conn.execute(statement)


def pack(k: Any) -> Any:
    return k.registry.pack(PACK, k.clock.today())


def _next_id(k: Any, prefix: str, table: str, column: str = "id") -> str:
    rows = k.store.query(f"SELECT {column} AS v FROM {table} WHERE {column} LIKE ?", (f"{prefix}-%",))
    highest = max([int(r["v"].split("-")[1]) for r in rows if r["v"].split("-")[1].isdigit()] or [0])
    return f"{prefix}-{highest + 1:04d}"


def _out(steps: dict[str, Any], step_id: str) -> dict[str, Any]:
    s = steps.get(step_id) or {}
    return (s.get("outputs") or {}) if s.get("status") == "done" else {}


def _user_name(k: Any, user_id: str) -> str:
    return next((u["name"] for u in k.users() if u["id"] == user_id), user_id)


def _first_user_with(k: Any, role: str, org_unit: str | None = None) -> str:
    for u in k.users():
        if role in (u.get("roles") or []) and (org_unit is None or "*" in u.get("org_units", []) or org_unit in u.get("org_units", [])):
            return u["id"]
    raise RecruitmentError(f"no demo user holds the role {role}", 500)


def _days_between(a: str, b: str) -> int:
    from datetime import date
    return (date.fromisoformat(b[:10]) - date.fromisoformat(a[:10])).days


def _is_staff(user: dict[str, Any]) -> bool:
    return bool(STAFF_ROLES & set(user["roles"]))


def require_staff(user: dict[str, Any]) -> None:
    if not _is_staff(user):
        raise RecruitmentError("the hiring pipeline is for the hiring team", 403)


# ── requisitions and jobs ───────────────────────────────────────────────────────

def _headcount_event(k: Any, request_id: str) -> dict[str, Any] | None:
    row = k.store.one("SELECT * FROM lifecycle_events WHERE person_id=? AND event=? ORDER BY seq LIMIT 1",
                      (request_id, HEADCOUNT_EVENT))
    if row:
        row["payload"] = loads(row["payload"], {})
    return row


def approved_headcount(k: Any) -> list[dict[str, Any]]:
    """Headcount approved in workforce planning that has no requisition yet, prefilled for the form."""
    linked = {r["request_id"] for r in k.store.query("SELECT request_id FROM recruitment_headcount_links")}
    roles = pack(k).tables["roles"]
    out = []
    for e in k.store.query("SELECT * FROM lifecycle_events WHERE event=? ORDER BY seq", (HEADCOUNT_EVENT,)):
        if e["person_id"] in linked:
            continue
        p = loads(e["payload"], {})
        suggested = next((r for r, v in roles.items() if v["org_unit"] == p.get("department")), None)
        out.append({"request_id": e["person_id"], "department": p.get("department"), "grade": p.get("grade"),
                    "headcount": int(p.get("headcount") or 1), "reason": p.get("reason") or "", "quarter": p.get("quarter"),
                    "approved_at": e["at"], "role": suggested})
    return out


def raise_requisition(k: Any, user: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    """Raise a requisition. With `headcount_request`, the headcount was already approved in workforce planning:
    grade and headcount come from that approval, headcount.approve is not asked again, and one approved request
    opens at most one requisition (asking twice returns the first)."""
    if not RAISE_ROLES & set(user["roles"]):
        raise RecruitmentError("only a hiring manager, talent acquisition or HR can raise a requisition", 403)
    role, grade = str(body.get("role") or ""), str(body.get("grade") or "")
    headcount = int(body.get("headcount") or 1)
    request_id = str(body.get("headcount_request") or "")
    if request_id:
        existing = k.store.one("SELECT requisition_id FROM recruitment_headcount_links WHERE request_id=?", (request_id,))
        if existing:
            row = _requisition_row(k, req_id=existing["requisition_id"])
            return {"requisition_id": row["id"], "job_id": row["job_id"], "run_id": row["run_id"], "duplicate": True}
        event = _headcount_event(k, request_id)
        if event is None:
            raise RecruitmentError("no approved headcount request with that number", 404)
        grade, headcount = str(event["payload"].get("grade")), int(event["payload"].get("headcount") or 1)
        if not body.get("reason"):
            body = {**body, "reason": event["payload"].get("reason") or ""}
    check = k.pdp.evaluate(PACK, {"check": "requisition", "role": role, "grade": grade, "headcount": headcount},
                           actor=f"human:{user['id']}")
    if not check.ok:
        raise RecruitmentError(f"{check.error} ({check.pack_ref} {check.error_rule}).", 422)
    rounds = [r["round"] for r in pack(k).tables["interview_rounds"][role]]
    panel = {r: [str(p) for p in (body.get("panel") or {}).get(r) or []] for r in rounds}
    missing = [r for r, people in panel.items() if not people]
    if missing:
        raise RecruitmentError(f"choose at least one interviewer for each round (missing: {', '.join(missing)})", 422)
    hiring_manager = str(body.get("hiring_manager") or user["id"])
    req_id = _next_id(k, "REQ", "recruitment_requisitions")
    job_id = "JOB-" + req_id.split("-")[1]
    if request_id:
        with k.store.tx() as conn:
            claimed = conn.execute("INSERT OR IGNORE INTO recruitment_headcount_links VALUES (?,?,?)",
                                   (request_id, req_id, k.clock.now_iso())).rowcount == 1
        if not claimed:     # a concurrent request opened it first
            return raise_requisition(k, user, body)
    try:
        run_id = k.orchestrator.start(REQ_WORKFLOW, subject_id=None, principal=k.principal(user["id"]),
                                      inputs={"requisition_id": req_id, "job_id": job_id, "role": role, "grade": grade,
                                              "headcount": headcount, "reason": str(body.get("reason") or ""),
                                              "hiring_manager": hiring_manager, "panel": panel, "headcount_request": request_id})
    except Exception:
        if request_id:
            with k.store.tx() as conn:
                conn.execute("DELETE FROM recruitment_headcount_links WHERE request_id=?", (request_id,))
        raise
    with k.store.tx() as conn:
        conn.execute("INSERT INTO recruitment_requisitions VALUES (?,?,?,?,?,?,?,?,?,?)",
                     (req_id, job_id, run_id, role, grade, headcount, hiring_manager, dumps(panel), user["id"], k.clock.now_iso()))
    return {"requisition_id": req_id, "job_id": job_id, "run_id": run_id, "duplicate": False}


def _requisition_row(k: Any, *, job_id: str | None = None, req_id: str | None = None) -> dict[str, Any]:
    row = (k.store.one("SELECT * FROM recruitment_requisitions WHERE job_id=?", (job_id,)) if job_id
           else k.store.one("SELECT * FROM recruitment_requisitions WHERE id=?", (req_id,)))
    if not row:
        raise RecruitmentError("no such job", 404)
    row["panel"] = loads(row["panel"], {})
    return row


def requisition_view(k: Any, row: dict[str, Any]) -> dict[str, Any]:
    run = k.orchestrator.run(row["run_id"])
    steps = k.orchestrator.steps(row["run_id"])
    profile = pack(k).tables["roles"][row["role"]]
    published = _out(steps, "publish_post")
    draft = _out(steps, "draft_post")
    request_id = run["inputs"].get("headcount_request") or ""
    linked = k.store.one("SELECT 1 AS x FROM recruitment_headcount_links WHERE request_id=? AND requisition_id=?",
                         (request_id, row["id"]))
    # Headcount is verified by this run's own approval, or by a recorded workforce approval linked to this requisition.
    verified = steps["approve_headcount"]["status"] == "done" or bool(request_id and linked and _headcount_event(k, request_id))
    if not verified and steps["approve_headcount"]["status"] == "skipped":
        stage = "Headcount not verified"
    elif steps["publish_post"]["status"] == "done":
        stage = "Published"
    elif run["status"] in ENDED:
        stage = "Headcount not approved" if steps["approve_headcount"]["status"] == "rejected" else "Stopped"
    else:
        first_open = next((sid for sid, s in steps.items() if s["status"] not in ("done", "skipped")), "")
        stage = REQ_STAGES.get(first_open, "In progress")
    return {
        "requisition_id": row["id"], "job_id": row["job_id"], "run_id": row["run_id"], "role": row["role"],
        "grade": row["grade"], "headcount": row["headcount"], "title": published.get("title") or draft.get("title") or profile["title"],
        "location": profile["location_name"], "summary": profile["summary"],
        "hiring_manager": {"id": row["hiring_manager"], "name": _user_name(k, row["hiring_manager"])},
        "raised_by": _user_name(k, row["raised_by"]), "raised_at": row["created_at"],
        "panel": {r: [{"id": p, "name": _user_name(k, p)} for p in people] for r, people in row["panel"].items()},
        "stage": stage, "published": stage == "Published" and verified, "status": run["status"],
        "headcount_request": request_id or None,
        "draft": draft or None, "post": published or None,
        "questions": _out(steps, "screen_questions").get("questions") or [],
        "questions_dropped": _out(steps, "screen_questions").get("dropped") or [],
        "decisions": stamps(k, [row["run_id"]]),
        "task": open_task_view(k, [row["run_id"]]),
    }


def job(k: Any, job_id: str) -> dict[str, Any]:
    return requisition_view(k, _requisition_row(k, job_id=job_id))


def published_jobs(k: Any) -> list[dict[str, Any]]:
    rows = k.store.query("SELECT * FROM recruitment_requisitions ORDER BY id")
    views = []
    for r in rows:
        r["panel"] = loads(r["panel"], {})
        v = requisition_view(k, r)
        if v["published"]:
            views.append(v)
    return views


def careers_job(k: Any, job_id: str) -> dict[str, Any]:
    """What an applicant sees: the published post and the job-related questions. No internal data."""
    v = job(k, job_id)
    if not v["published"]:
        raise RecruitmentError("this job is not open for applications", 404)
    questions = pack(k).tables["knockout_questions"]
    return {"job_id": v["job_id"], "title": v["post"].get("title") or v["title"], "body": v["post"].get("body") or "",
            "location": v["location"], "grade": v["grade"],
            "knockout_questions": [{"field": f, "ask": q["ask"], "kind": q["kind"]} for f, q in questions.items()]}


# ── applications ────────────────────────────────────────────────────────────────

def _email_key(email: str) -> str:
    return hashlib.sha256(email.strip().lower().encode()).hexdigest()[:24]


def apply(k: Any, job_id: str, form: dict[str, Any]) -> dict[str, Any]:
    """A candidate applies. Consent basis: they gave us their data for this job (sourcing_basis SB-001).
    Applying twice with the same email returns the first application: a retried request applies once."""
    post = careers_job(k, job_id)
    name = str(form.get("name") or "").strip()
    email = str(form.get("email") or "").strip()
    resume = str(form.get("resume_text") or "").strip()
    if not name or len(name) > 80:
        raise RecruitmentError("please give your name", 422)
    if "@" not in email or not email.lower().endswith(SYNTHETIC_EMAIL_DOMAINS):
        raise RecruitmentError("this demo accepts synthetic email addresses only (for example name@example.net)", 422)
    if not 40 <= len(resume) <= 8000:
        raise RecruitmentError("please paste your résumé text (at least a few lines)", 422)
    asked = {q["field"]: q["kind"] for q in post["knockout_questions"]}
    raw_answers = form.get("answers") or {}
    answers: dict[str, Any] = {}
    for field, kind in asked.items():
        value = raw_answers.get(field)
        if value in (None, ""):
            raise RecruitmentError("please answer every question on the form", 422)
        answers[field] = int(value) if kind == "number" else value in (True, "true", "yes", "on", 1)
    known = {"name", "email", "resume_text", "answers"}
    ignored = sorted(set(form) - known) + sorted(set(raw_answers) - set(asked))

    key = _email_key(email)
    existing = k.store.one("SELECT * FROM recruitment_applications WHERE job_id=? AND email_key=?", (job_id, key))
    if existing:
        return {"application_id": existing["id"], "access_code": existing["access_code"], "duplicate": True, "ignored_fields": ignored}

    basis = k.pdp.evaluate("sourcing_basis", {"source": "ats_applicant"}, actor="kernel:recruitment.apply")
    app_id = _next_id(k, "APP", "recruitment_applications")
    code = secrets.token_hex(4)
    with k.store.tx() as conn:
        cur = conn.execute("INSERT OR IGNORE INTO recruitment_applications (id, job_id, email_key, access_code, created_at) "
                           "VALUES (?,?,?,?,?)", (app_id, job_id, key, code, k.clock.now_iso()))
        inserted = cur.rowcount == 1
    if not inserted:            # a concurrent duplicate won the race
        existing = k.store.one("SELECT * FROM recruitment_applications WHERE job_id=? AND email_key=?", (job_id, key))
        return {"application_id": existing["id"], "access_code": existing["access_code"], "duplicate": True, "ignored_fields": ignored}

    req = _requisition_row(k, job_id=job_id)
    k.sor.create_person(app_id, "candidate", name,
                        {"status": "applicant", "job_id": job_id, "resume_text": resume, "source": "careers_page",
                         "applied_at": k.clock.now_iso()},
                        pii={"personal_email": email}, processing_mode=basis.outputs["mode"],
                        lawful_basis=basis.outputs["basis"], actor="kernel:recruitment.apply")
    k.sor.event(app_id, "consent.recorded", {"purpose": f"recruitment for {job_id}", "basis": basis.outputs["basis"],
                                             "rule": basis.rule_ids, "pack": basis.pack_ref}, "kernel:recruitment.apply")
    jv = job(k, job_id)
    interviewers = sorted({p for people in req["panel"].values() for p in people})
    try:
        run_id = k.orchestrator.start(APP_WORKFLOW, subject_id=app_id, principal=k.principal(_first_user_with(k, "talent_acquisition_lead")),
                                      inputs={"application_id": app_id, "job_id": job_id, "requisition_id": req["id"],
                                              "job_title": post["title"], "role": req["role"], "grade": req["grade"],
                                              "answers": answers, "questions": jv["questions"], "panel": req["panel"],
                                              "interviewers": interviewers})
    except Exception:
        with k.store.tx() as conn:
            conn.execute("DELETE FROM recruitment_applications WHERE id=?", (app_id,))
        raise
    with k.store.tx() as conn:
        conn.execute("UPDATE recruitment_applications SET run_id=? WHERE id=?", (run_id, app_id))
    return {"application_id": app_id, "access_code": code, "duplicate": False, "ignored_fields": ignored}


def _app_row(k: Any, app_id: str) -> dict[str, Any]:
    row = k.store.one("SELECT * FROM recruitment_applications WHERE id=?", (app_id,))
    if not row or not row["run_id"]:
        raise RecruitmentError("no such application", 404)
    return row


def _check_code(row: dict[str, Any], code: str | None) -> None:
    if not code or not hmac.compare_digest(str(code), row["access_code"]):
        raise RecruitmentError("this link is not valid for that application", 403)


def _run_ids(k: Any, app_id: str) -> list[str]:
    row = _app_row(k, app_id)
    moves = k.store.query("SELECT run_id FROM recruitment_reschedules WHERE application_id=? ORDER BY attempt", (app_id,))
    return [row["run_id"]] + [m["run_id"] for m in moves]


def stage_of(steps: dict[str, Any], run: dict[str, Any]) -> str:
    def done(s: str) -> bool:
        return steps.get(s, {}).get("status") == "done"
    if done("record_acceptance"):
        return "hired"
    if run["status"] in ENDED or done("reject_candidate") or done("record_decline"):
        return "closed"
    if done("final_decision"):
        return "offer"
    if done("shortlist") and run["facts"].get("shortlisted"):
        return "interview" if done("book_interviews") else "shortlisted"
    if done("score") and done("screening_summary"):
        return "screened"
    return "applied"


def _stage_since(k: Any, steps: dict[str, Any], stage: str, applied_at: str) -> str:
    marker = {"screened": "screening_summary", "shortlisted": "shortlist", "interview": "book_interviews", "offer": "final_decision",
              "hired": "record_acceptance"}.get(stage)
    return (steps.get(marker, {}).get("finished_at") if marker else None) or applied_at


# ── who decided what ────────────────────────────────────────────────────────────

def stamps(k: Any, run_ids: list[str]) -> list[dict[str, Any]]:
    """Every decision a person made on these runs, oldest first: the "a person decided" stamps."""
    marks = ",".join("?" for _ in run_ids)
    rows = k.store.query(f"SELECT * FROM human_queue WHERE run_id IN ({marks}) AND status='decided' ORDER BY decided_at", run_ids)
    out = []
    for r in rows:
        packet = loads(r["packet"], {})
        what = r["action"] or packet.get("task") or r["kind"]
        decision = loads(r["decision"], {}) or {}
        for a in loads(r["approvals"], []):
            out.append({"what": DECISION_NAMES.get(what, r["title"]), "action": what, "decision": a["decision"],
                        "by": a["name"], "role": ROLE_NAMES.get(next(iter(a.get("roles") or []), ""), "a person"),
                        "at": a["at"], "receipt_id": a["receipt_id"],
                        "choice": (decision.get("values") or {}).get("choice") or (decision.get("values") or {}).get("response")})
    return out


def _task(k: Any, item: dict[str, Any]) -> dict[str, Any]:
    entry = k.registry.reserved.entries.get(item["action"] or "")
    sequential = bool(entry and entry.mode == "sequential")
    packet = item["packet"] or {}
    return {"id": item["id"], "kind": item["kind"], "action": item["action"], "task": packet.get("task"),
            "title": item["title"], "question": item["question"], "context_hash": item["context_hash"],
            "approver_roles": item["approver_roles"], "for_candidate": bool(packet.get("assignee_person")),
            "next_role": item["approver_roles"][len(item["approvals"])] if sequential else None,
            "approvals": [{"name": a["name"], "decision": a["decision"]} for a in item["approvals"]],
            "summary": packet.get("summary"), "run_id": item["run_id"], "step_id": item["step_id"]}


def open_items(k: Any, run_ids: list[str]) -> list[dict[str, Any]]:
    return [i for i in k.queue.list("open", limit=2000) if i["run_id"] in run_ids]


def open_task_view(k: Any, run_ids: list[str]) -> dict[str, Any] | None:
    items = open_items(k, run_ids)
    return _task(k, items[0]) if items else None


# ── candidate actions (on their own application page, with the access code) ─────

def candidate_principal(k: Any, app_id: str) -> Principal:
    person = k.sor.person(app_id) or {"display_name": app_id}
    return Principal(id=f"candidate:{app_id}", kind="human", name=person["display_name"], roles=["candidate"], person_id=app_id)


def candidate_act(k: Any, app_id: str, code: str | None, task: str, values: dict[str, Any]) -> dict[str, Any]:
    row = _app_row(k, app_id)
    _check_code(row, code)
    run_ids = _run_ids(k, app_id)
    item = next((i for i in open_items(k, run_ids) if (i["packet"] or {}).get("task") == task), None)
    if item is None:
        # Nothing open: already answered (a retried click) or not asked yet. Either way, nothing to do twice.
        if any(s["action"] == task for s in stamps(k, run_ids)):
            return {"status": "already_done"}
        raise RecruitmentError("there is nothing to answer here right now", 409)
    run = k.orchestrator.run(item["run_id"])
    steps = k.orchestrator.steps(item["run_id"])
    clean = _clean_candidate_values(k, task, values, run, steps)
    try:
        decided = k.queue.decide(item["id"], candidate_principal(k, app_id), "submit", context_hash_seen=item["context_hash"],
                                 values=clean, subject=app_id, channel="careers")
    except QueueError as exc:
        if exc.status == 409 and "already" in str(exc):
            return {"status": "already_done"}
        raise RecruitmentError(str(exc), exc.status) from exc
    k.orchestrator.on_decision(decided)
    if task == "offer_response":
        ensure_onboarding(k, app_id)
    return {"status": "submitted"}


def _clean_candidate_values(k: Any, task: str, values: dict[str, Any], run: dict[str, Any], steps: dict[str, Any]) -> dict[str, Any]:
    if task == "screening_chat":
        questions = run["inputs"].get("questions") or []
        answers = [str(a or "").strip() for a in values.get("answers") or []]
        if len(answers) != len(questions) or any(not a or len(a) > 1500 for a in answers):
            raise RecruitmentError("please answer every question (up to 1,500 characters each)", 422)
        return {"answers": [{"id": f"q{n + 1}", "label": q, "text": a} for n, (q, a) in enumerate(zip(questions, answers))]}
    if task == "pick_slot":
        slot = str(values.get("slot") or "")
        if slot not in (_out(steps, "propose_slots").get("options") or {}):
            raise RecruitmentError("please pick one of the times offered", 422)
        return {"slot": slot}
    if task == "offer_response":
        response = str(values.get("response") or "")
        if response not in ("accept", "decline"):
            raise RecruitmentError("please accept or decline", 422)
        return {"response": response}
    raise RecruitmentError("unknown task", 400)


# ── staff actions ────────────────────────────────────────────────────────────────

def offer_words(pay: int, start: str) -> dict[str, str]:
    """The pay with Indian commas and the date in words, for the message the candidate reads."""
    try:
        day = date.fromisoformat(start)
    except ValueError:
        raise RecruitmentError("choose a start date", 422) from None
    return {"pay_text": rupees(pay), "start_text": f"{day.day} {day:%B %Y}"}


def staff_act(k: Any, user: dict[str, Any], item_id: str, body: dict[str, Any]) -> dict[str, Any]:
    """A member of staff answers the task or decision in front of them. The kernel checks role and context hash."""
    require_staff(user)
    item = k.queue.get(item_id)
    run = k.orchestrator.run(item["run_id"]) if item.get("run_id") else None
    if not run or run["workflow"] not in (REQ_WORKFLOW, APP_WORKFLOW, MOVE_WORKFLOW):
        raise RecruitmentError("not a recruitment item", 404)
    task = (item["packet"] or {}).get("task")
    values = dict(body.get("values") or {})
    decision = body.get("decision", "approve")
    if task == "shortlist":
        if values.get("choice") not in ("shortlist", "reject"):
            raise RecruitmentError("choose shortlist or propose rejection", 422)
        if values["choice"] == "reject" and len(str(values.get("reason") or "").strip()) < 10:
            raise RecruitmentError("a proposed rejection needs a reason the hiring manager can read", 422)
        decision = "submit"
    elif task == "draft_offer":
        values = {"offer_ctc_inr": int(values.get("offer_ctc_inr") or 0), "start_date": str(values.get("start_date") or ""),
                  "band_exception_note": str(values.get("band_exception_note") or "").strip()}
        if len(values["start_date"]) != 10:
            raise RecruitmentError("choose a start date", 422)
        check = k.pdp.evaluate(PACK, {"check": "offer", "grade": run["inputs"]["grade"], **values}, actor=f"human:{user['id']}",
                               run_id=run["id"])
        if not check.ok:
            raise RecruitmentError(f"{check.error} ({check.pack_ref} {check.error_rule}).", 422)
        values |= offer_words(values["offer_ctc_inr"], values["start_date"])
        values |= {f"{edge}_text": rupees(check.outputs[edge]) for edge in ("band_min", "band_max")}
        decision = "submit"
    elif task == "publish_job_post":
        values = {"title": str(values.get("title") or "").strip(), "body": str(values.get("body") or "").strip()}
        if not values["title"] or len(values["body"]) < 40:
            raise RecruitmentError("the post needs a title and a body", 422)
        decision = "submit"
    elif task == "panel_feedback":
        raise RecruitmentError("panel feedback is sent from the interview feedback form", 409)
    elif (item["packet"] or {}).get("assignee_person"):
        raise RecruitmentError("this task belongs to the candidate", 403)
    try:
        decided = k.decide(item_id, user["id"], decision, context_hash=body["context_hash"], note=str(body.get("note") or ""),
                           values=values)
    except QueueError as exc:
        raise RecruitmentError(str(exc), exc.status) from exc
    return {"status": decided["status"], "approvals": len(decided["approvals"])}


def submit_feedback(k: Any, user: dict[str, Any], app_id: str, body: dict[str, Any]) -> dict[str, Any]:
    """One interviewer's form for one round. Stored once; when every round is in, the panel task completes."""
    run_ids = _run_ids(k, app_id)
    run = k.orchestrator.run(run_ids[0])
    round_id = str(body.get("round") or "")
    rounds = {r["round"]: r for r in pack(k).tables["interview_rounds"][run["inputs"]["role"]]}
    if round_id not in rounds:
        raise RecruitmentError("unknown interview round", 422)
    if user["id"] not in (run["inputs"]["panel"].get(round_id) or []):
        raise RecruitmentError("only this round's interviewer can write its feedback", 403)
    item = next((i for i in open_items(k, run_ids) if (i["packet"] or {}).get("task") == "panel_feedback"), None)
    if item is None:
        raise RecruitmentError("feedback opens once the interviews are booked", 409)
    scale = {int(s) for s in pack(k).tables["competency_scale"]}
    marks = {c: int((body.get("competencies") or {}).get(c) or 0) for c in rounds[round_id]["competencies"]}
    if any(v not in scale for v in marks.values()):
        raise RecruitmentError("mark every competency on the scale", 422)
    comments = str(body.get("comments") or "").strip()
    if len(comments) < 20:
        raise RecruitmentError("write a few sentences of comments about what you saw", 422)
    with k.store.tx() as conn:
        cur = conn.execute("INSERT OR IGNORE INTO recruitment_feedback VALUES (?,?,?,?,?,?)",
                           (app_id, round_id, user["id"], dumps(marks), comments, k.clock.now_iso()))
        if cur.rowcount == 0:
            raise RecruitmentError("feedback for this round is already in", 409)
    k.audit.append(AuditEntry(actor=f"human:{user['id']}", action="recruitment.panel_feedback", kind="human", outcome="ok",
                              run_id=run_ids[0], inputs={"application": app_id, "round": round_id, "competencies": marks}))
    rows = feedback_rows(k, app_id)
    if set(rounds) <= {r["round"] for r in rows}:
        values = {"feedback": [{"id": r["round"], "label": rounds[r["round"]]["name"], "text": r["comments"],
                                "competencies": r["competencies"]} for r in rows]}
        try:
            k.decide(item["id"], user["id"], "submit", context_hash=item["context_hash"], values=values,
                     note="every round's feedback is in")
        except QueueError as exc:
            raise RecruitmentError(str(exc), exc.status) from exc
        return {"status": "panel_complete"}
    return {"status": "saved", "waiting_for": sorted(set(rounds) - {r["round"] for r in rows})}


def feedback_rows(k: Any, app_id: str) -> list[dict[str, Any]]:
    rows = k.store.query("SELECT * FROM recruitment_feedback WHERE application_id=? ORDER BY at", (app_id,))
    for r in rows:
        r["competencies"] = loads(r["competencies"], {})
        r["by_name"] = _user_name(k, r["by_user"])
    return rows


def reschedule(k: Any, user: dict[str, Any], app_id: str, reason: str) -> dict[str, Any]:
    require_staff(user)
    bookings = current_bookings(k, app_id)
    if not bookings:
        raise RecruitmentError("there are no booked interviews to move", 409)
    run_ids = _run_ids(k, app_id)
    for rid in run_ids[1:]:
        if k.orchestrator.run(rid)["status"] not in ("completed",) + ENDED:
            raise RecruitmentError("a reschedule is already in progress", 409)
    main = k.orchestrator.run(run_ids[0])
    if k.orchestrator.steps(run_ids[0])["panel_feedback"]["status"] == "done":
        raise RecruitmentError("the interviews have already happened", 409)
    attempt = len(run_ids)
    run_id = k.orchestrator.start(MOVE_WORKFLOW, subject_id=app_id, principal=k.principal(_first_user_with(k, "talent_acquisition_lead")),
                                  inputs={"application_id": app_id, "job_title": main["inputs"]["job_title"],
                                          "role": main["inputs"]["role"], "attempt": attempt, "reason": reason,
                                          "old_bookings": [{"round": b["round"], "booking_id": b["booking_id"]} for b in bookings],
                                          "panel": main["inputs"]["panel"], "interviewers": main["inputs"]["interviewers"]})
    with k.store.tx() as conn:
        conn.execute("INSERT INTO recruitment_reschedules VALUES (?,?,?,?,?,?)",
                     (app_id, attempt, run_id, reason, user["id"], k.clock.now_iso()))
    return {"run_id": run_id, "attempt": attempt}


def _bookings_from(steps: dict[str, Any], book_step: str) -> list[dict[str, Any]]:
    picked = _out(steps, "pick_slot").get("slot")
    option = (_out(steps, "propose_slots").get("options") or {}).get(picked) or {}
    by_round = {r["round"]: r for r in option.get("rounds") or []}
    out = []
    for item in _out(steps, book_step).get("items") or []:
        round_id = (item.get("key") or "").split(":")[2]
        r = by_round.get(round_id, {})
        out.append({"round": round_id, "name": r.get("name"), "start": r.get("start"), "end": r.get("end"),
                    "interviewers": r.get("interviewers") or [], "booking_id": item.get("record_id"), "key": item.get("key")})
    return out


def current_bookings(k: Any, app_id: str) -> list[dict[str, Any]]:
    run_ids = _run_ids(k, app_id)
    for rid in reversed(run_ids[1:]):
        steps = k.orchestrator.steps(rid)
        if steps["book_new"]["status"] == "done":
            return _bookings_from(steps, "book_new")
    return _bookings_from(k.orchestrator.steps(run_ids[0]), "book_interviews")


def cancellations(k: Any, app_id: str) -> list[dict[str, Any]]:
    out = []
    for rid in _run_ids(k, app_id)[1:]:
        for item in _out(k.orchestrator.steps(rid), "cancel_old").get("items") or []:
            rec = k.mocks.by_reference("calendar", item["key"])
            if rec:
                out.append({"receipt_id": rec[0]["id"], **rec[0]["data"]})
    return out


# ── hand-off to onboarding: exactly once ──────────────────────────────────────

def ensure_onboarding(k: Any, app_id: str) -> dict[str, Any] | None:
    """Start onboarding for an accepted offer, once. The keyed `hire.offer_accepted` event is the trigger; the
    primary key on recruitment_handoffs is the guard, so retries and concurrent requests start one run."""
    run_ids = _run_ids(k, app_id)
    steps = k.orchestrator.steps(run_ids[0])
    if steps["record_acceptance"]["status"] != "done":
        return None
    employee_id = "EMP-R" + app_id.split("-")[1]
    with k.store.tx() as conn:
        cur = conn.execute("INSERT OR IGNORE INTO recruitment_handoffs (application_id, employee_id, at) VALUES (?,?,?)",
                           (app_id, employee_id, k.clock.now_iso()))
        first = cur.rowcount == 1
    if not first:
        return k.store.one("SELECT * FROM recruitment_handoffs WHERE application_id=?", (app_id,))
    try:
        run = k.orchestrator.run(run_ids[0])
        _create_pre_joiner(k, app_id, employee_id, run, _out(steps, "draft_offer"))
        profile = pack(k).tables["roles"][run["inputs"]["role"]]
        owner = _first_user_with(k, pack(k).tables["handoff"]["onboarding_owner_role"], profile["org_unit"])
        onboarding_run = k.orchestrator.start("onboarding", subject_id=employee_id, inputs={}, principal=k.principal(owner))
    except Exception:
        with k.store.tx() as conn:
            conn.execute("DELETE FROM recruitment_handoffs WHERE application_id=?", (app_id,))
        raise
    with k.store.tx() as conn:
        conn.execute("UPDATE recruitment_handoffs SET onboarding_run_id=? WHERE application_id=?", (onboarding_run, app_id))
    k.sor.event(app_id, "hire.handed_to_onboarding", {"employee_id": employee_id, "onboarding_run": onboarding_run}, "agent:recruitment")
    k.audit.append(AuditEntry(actor="agent:recruitment", action="recruitment.handoff.onboarding", kind="step", outcome="ok",
                              run_id=run_ids[0], inputs={"application": app_id, "event": "hire.offer_accepted"},
                              detail={"employee_id": employee_id, "onboarding_run": onboarding_run, "guard": "recruitment_handoffs primary key"}))
    return k.store.one("SELECT * FROM recruitment_handoffs WHERE application_id=?", (app_id,))


def _create_pre_joiner(k: Any, app_id: str, employee_id: str, run: dict[str, Any], offer: dict[str, Any]) -> None:
    """The new joiner's employee record. Identity and bank details are synthetic placeholders (collected at joining)."""
    person = k.sor.person(app_id)
    name = person["display_name"]
    profile = pack(k).tables["roles"][run["inputs"]["role"]]
    hm = _requisition_row(k, job_id=run["inputs"]["job_id"])["hiring_manager"]
    n = int(app_id.split("-")[1])
    local = name.lower().replace(" ", ".")
    attrs = {"status": "pre_joining", "grade": run["inputs"]["grade"], "role_family": profile["family"], "role_title": profile["title"],
             "location": profile["location"], "org_unit": profile["org_unit"],
             "employment_type": pack(k).tables["handoff"]["employment_type"], "date_of_joining": offer.get("start_date"),
             "start_date": offer.get("start_date"), "email": f"{local}@tbo-synthetic.example", "email_local": local,
             "manager_id": "EMP-2101", "manager_name": _user_name(k, hm), "buddy_id": "EMP-2207", "buddy_name": "Tanvi Kulkarni",
             "id_scan_quality": 0.95, "id_scan_text": f"GOVERNMENT PHOTO ID · NAME {name.upper()} · NO SYN-R{n:05d} · ISSUED 2020",
             "hired_from": app_id}
    pan = f"SYNPR{n:04d}H"
    k.sor.create_person(employee_id, "employee", name, attrs, actor="agent:recruitment",
                        pii={"pan": pan, "identity_key": f"IK-{pan}", "bank_account": f"SYN-R{n:07d}", "personal_email": f"joiner{n}@example.net"})
    k.sor.add_spell(f"SP-{employee_id}-1", employee_id, str(offer.get("start_date")), attrs["employment_type"], attrs["grade"])


def sweep_handoffs(k: Any) -> int:
    started = 0
    for row in k.store.query("SELECT a.id FROM recruitment_applications a LEFT JOIN recruitment_handoffs h "
                             "ON h.application_id=a.id WHERE h.application_id IS NULL AND a.run_id IS NOT NULL"):
        if ensure_onboarding(k, row["id"]):
            started += 1
    return started


# ── reads ───────────────────────────────────────────────────────────────────────

def application_card(k: Any, row: dict[str, Any]) -> dict[str, Any]:
    run = k.orchestrator.run(row["run_id"])
    steps = k.orchestrator.steps(row["run_id"])
    person = k.sor.person(row["id"]) or {"display_name": row["id"]}
    stage = stage_of(steps, run)
    since = _stage_since(k, steps, stage, row["created_at"])
    days = max(_days_between(since, k.clock.today()), 0)
    sla = k.pdp.evaluate(PACK, {"check": "stage_sla", "stage": stage, "days_in_stage": days}, actor="kernel:recruitment", audit=False)
    score = _out(steps, "score")
    items = open_items(k, _run_ids(k, row["id"]))
    return {"id": row["id"], "name": person["display_name"], "job_id": row["job_id"], "stage": stage,
            "stage_label": pack(k).tables["stages"][stage]["label"], "days_in_stage": days,
            "sla_days": sla.outputs.get("sla_days"), "overdue": bool(sla.outputs.get("overdue")),
            "score": score.get("score"), "must_have_met": score.get("must_have_met"), "knocked_out": score.get("knocked_out"),
            "waiting_for": ("the candidate" if items and (items[0]["packet"] or {}).get("assignee_person")
                            else ", ".join(ROLE_NAMES.get(r, r) for r in items[0]["approver_roles"][:1]) if items else None),
            "applied_at": row["created_at"], "status": run["status"]}


def pipeline(k: Any, job_id: str) -> dict[str, Any]:
    v = job(k, job_id)
    rows = k.store.query("SELECT * FROM recruitment_applications WHERE job_id=? AND run_id IS NOT NULL ORDER BY created_at", (job_id,))
    cards = [application_card(k, r) for r in rows]
    stages = pack(k).tables["stages"]
    columns = []
    for s in STAGE_ORDER:
        in_col = [c for c in cards if c["stage"] == s]
        in_col.sort(key=lambda c: (-(c["score"] or 0), c["applied_at"]))       # rank by rule score, a person decides
        columns.append({"stage": s, "label": stages[s]["label"], "sla_days": stages[s]["sla_days"], "cards": in_col})
    return {"job": v, "columns": columns, "total": len(cards)}


def model_calls(k: Any, run_ids: list[str]) -> list[dict[str, Any]]:
    marks = ",".join("?" for _ in run_ids)
    rows = k.store.query(f"SELECT step_id, skill, model, tier, prompt_version, outbound_payload, stripped_fields, inr, at "
                         f"FROM model_calls WHERE run_id IN ({marks}) ORDER BY at", run_ids)
    for r in rows:
        r["payload"] = loads(r.pop("outbound_payload"), {})
        r["stripped"] = loads(r.pop("stripped_fields"), [])
    return rows


def application_detail(k: Any, app_id: str) -> dict[str, Any]:
    row = _app_row(k, app_id)
    run_ids = _run_ids(k, app_id)
    run = k.orchestrator.run(run_ids[0])
    steps = k.orchestrator.steps(run_ids[0])
    person = k.sor.person(app_id) or {"attrs": {}}
    rounds = pack(k).tables["interview_rounds"][run["inputs"]["role"]]
    latest = k.orchestrator.steps(run_ids[-1]) if len(run_ids) > 1 else steps
    handoff = k.store.one("SELECT * FROM recruitment_handoffs WHERE application_id=?", (app_id,))
    return {
        **application_card(k, row),
        "job_title": run["inputs"]["job_title"], "role": run["inputs"]["role"], "grade": run["inputs"]["grade"],
        "run_ids": run_ids, "access_code": row["access_code"],
        "resume_text": person["attrs"].get("resume_text", ""),
        "answers": run["inputs"].get("answers") or {},
        "knockout_questions": pack(k).tables["knockout_questions"],
        "claims": _out(steps, "extract_claims") or None,
        "scorecard": _out(steps, "score") or None,
        "chat": {"questions": run["inputs"].get("questions") or [],
                 "answers": _out(steps, "screening_chat").get("answers") or [],
                 "summary": _out(steps, "screening_summary") or None},
        "schedule": {"options": _out(latest, "propose_slots").get("options") or {},
                     "picked": _out(latest, "pick_slot").get("slot"),
                     "bookings": current_bookings(k, app_id), "cancellations": cancellations(k, app_id),
                     "reschedules": len(run_ids) - 1},
        "rounds": rounds, "competency_scale": pack(k).tables["competency_scale"],
        "panel": {r: [{"id": p, "name": _user_name(k, p)} for p in people] for r, people in run["inputs"]["panel"].items()},
        "feedback": feedback_rows(k, app_id),
        "panel_summary": _out(steps, "panel_summary") or None,
        "offer": {"draft": _out(steps, "draft_offer") or None, "check": _out(steps, "check_offer") or None,
                  "extended": steps["extend_offer"]["status"] == "done", "response": _out(steps, "candidate_response").get("response"),
                  "band": pack(k).tables["pay_bands"].get(run["inputs"]["grade"])},
        "decisions": stamps(k, run_ids),
        "tasks": [_task(k, i) for i in open_items(k, run_ids)],
        "model_calls": model_calls(k, run_ids),
        "onboarding": handoff,
    }


def _work_email(k: Any, app_id: str) -> str | None:
    """The hire's new work email, once onboarding has made the account. Shown only on their own page."""
    try:
        accounts = k.registry.connectors["directory"].query("accounts", {})
    except TransportError:
        return None                        # the directory is down: the page works, and the address appears later
    return next((a["email"] for a in accounts if a["employee_ref"] == "EMP-R" + app_id.split("-")[1] and a["status"] == "active"), None)


def status_view(k: Any, app_id: str, code: str | None) -> dict[str, Any]:
    """The candidate's own page: where it stands, what a person decided, and anything waiting for them."""
    row = _app_row(k, app_id)
    _check_code(row, code)
    run_ids = _run_ids(k, app_id)
    run = k.orchestrator.run(run_ids[0])
    steps = k.orchestrator.steps(run_ids[0])
    latest = k.orchestrator.steps(run_ids[-1])
    card = application_card(k, row)
    mine = [_task(k, i) for i in open_items(k, run_ids) if (i["packet"] or {}).get("assignee_person") == app_id]
    offer = _out(steps, "draft_offer") if steps["extend_offer"]["status"] == "done" else {}
    decisions = [{**d, "by": None} for d in stamps(k, run_ids) if d["action"] not in ("publish_job_post",)]
    return {"application_id": app_id, "name": card["name"], "job_title": run["inputs"]["job_title"], "work_email": _work_email(k, app_id),
            "stage": card["stage"], "stage_label": card["stage_label"], "status": run["status"],
            "decisions": decisions, "task": mine[0] if mine else None,
            "questions": run["inputs"].get("questions") or [],
            "options": _out(latest, "propose_slots").get("options") or {},
            "bookings": [{k2: b[k2] for k2 in ("name", "start", "end")} for b in current_bookings(k, app_id)],
            "offer": {"offer_ctc_inr": offer.get("offer_ctc_inr"), "start_date": offer.get("start_date")} if offer else None,
            "withdrawn": any(e["event"] == "hire.offer_withdrawn" for e in k.sor.events("EMP-R" + app_id.split("-")[1])),
            "onboarding_started": bool(k.store.one("SELECT 1 AS x FROM recruitment_handoffs WHERE application_id=? AND onboarding_run_id IS NOT NULL", (app_id,)))}


def overview(k: Any, user: dict[str, Any]) -> dict[str, Any]:
    sweep_handoffs(k)
    reqs = []
    for r in k.store.query("SELECT * FROM recruitment_requisitions ORDER BY id DESC"):
        r["panel"] = loads(r["panel"], {})
        v = requisition_view(k, r)
        v["applications"] = k.store.one("SELECT COUNT(*) AS n FROM recruitment_applications WHERE job_id=? AND run_id IS NOT NULL",
                                        (r["job_id"],))["n"]
        reqs.append(v)
    p = pack(k)
    return {"requisitions": reqs, "approved_headcount": approved_headcount(k), "today": k.clock.today(), "policy": {
        "ref": p.ref, "roles": {r: {"title": v["title"], "location": v["location_name"]} for r, v in p.tables["roles"].items()},
        "grades": list(p.tables["pay_bands"].keys()), "pay_bands": p.tables["pay_bands"], "stages": p.tables["stages"],
        "interview_rounds": p.tables["interview_rounds"]},
        "people": [{"id": u["id"], "name": u["name"], "title": u["title"]} for u in k.users()
                   if {"hiring_manager", "reporting_manager", "dept_head"} & set(u.get("roles") or [])],
        "can_raise": bool(RAISE_ROLES & set(user["roles"]))}


def ask_ai(k: Any, user: dict[str, Any], app_id: str, action: str) -> dict[str, Any]:
    """Governance demo: the agent tries to reject or extend an offer. The kernel refuses (reserved) and logs it."""
    if action not in ("hire.reject_candidate", "hire.extend_offer", "hire.final_decision"):
        raise RecruitmentError("unknown action", 400)
    run_id = _run_ids(k, app_id)[0]
    agent = Principal(id="agent:recruitment@v1", kind="agent", name="recruitment agent", on_behalf_of=k.principal(user["id"]))
    result = k.executor.submit(ProposedAction(action=action, args={"application": app_id}, idem_key=f"ai:{action}:{app_id}",
                                              run_id=run_id, subject_id=app_id, workflow=APP_WORKFLOW, skill="recruit.score"),
                               agent, k.sor.subject_view(app_id))
    return {"refused": result.outcome == "refused", "status": result.status, "reason": result.reason,
            "policy_versions": result.policy_versions, "audit_seq": result.audit_seq}
