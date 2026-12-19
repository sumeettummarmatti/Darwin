"""Performance module: the review cycle and improvement plans (PIP).

Everything here reads workflow runs or hands a person's choice to the kernel. Nothing decides:
ratings, calibration, publishing, starting a PIP and its outcome are reserved decisions in the queue,
and the kernel checks the role of whoever acts. The rules (cycle windows, rating scale, goal rules,
recency threshold, PIP terms) come from policies/performance.v1.yaml.
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException

from apps.api import access
from apps.api.auth import current_user
from apps.api.routes._kernel_record import acting
from apps.api.routes import kernel
from core import org
from core.queue import QueueError
from core.types import Principal, ProposedAction
from skills.perf_goal_check.handler import clean_goals, goal_facts

router = APIRouter(prefix="/api/performance", tags=["performance"])

REVIEW = "performance_review"
PIP = "pip"

# What a person sees as the stage, keyed by the first step that is not finished yet.
STAGES = {
    "check_goals": "Checking goals",
    "approve_goals": "Goals waiting for approval",
    "record_goals": "Goals agreed",
    "self_review": "Self review and feedback",
    "collect_feedback": "Self review and feedback",
    "summarise": "Preparing the summary",
    "recency_check": "Preparing the summary",
    "manager_rating": "Waiting for the manager's rating",
    "check_manager_rating": "Waiting for the manager's rating",
    "calibrate": "In calibration",
    "publish": "Ready to publish",
    "compute_final": "Publishing",
    "record_final": "Publishing",
    "acknowledge": "Published, not yet read",
    "record_acknowledgement": "Published, not yet read",
}
RATING_FIELDS = ("rating", "calibrated_rating", "final_rating")


# ── helpers ───────────────────────────────────────────────────────────────────

def _pack(k: Any) -> Any:
    return k.registry.pack("performance", k.clock.today())


def _policy_view(k: Any) -> dict[str, Any]:
    pack = _pack(k)
    t = pack.tables
    return {
        "ref": pack.ref,
        "cycle": t["cycle"],
        "rating_labels": {int(r): label for r, label in t["rating_labels"].items()},
        "guideline_pct": {int(r): pct for r, pct in t["guideline_distribution_pct"].items()},
        "goals": t["goals"],
        "recency": t["recency"],
        "pip": t["pip"],
        "pip_outcomes": t["pip_outcomes"],
    }


def _latest_runs(k: Any, workflow: str) -> dict[str, dict[str, Any]]:
    """Latest run per person for a workflow."""
    rows = k.store.query("SELECT id, subject FROM workflow_runs WHERE workflow=? ORDER BY created_at, id", (workflow,))
    return {r["subject"]: k.orchestrator.run(r["id"]) for r in rows if r["subject"]}


def _open_item(k: Any, run_id: str, own: bool = False) -> dict[str, Any] | None:
    """What the run waits for. The self review and the manager's comments are open together, so the person
    it is about (`own`) is shown their task first, and everybody else the manager's."""
    items = sorted((i for i in k.queue.list("open") if i["run_id"] == run_id), key=lambda i: ("employee" in i["approver_roles"]) != own)
    if not items:
        return None
    i = items[0]
    entry = k.registry.reserved.entries.get(i["action"] or "")
    sequential = bool(entry and entry.mode == "sequential")
    return {"id": i["id"], "kind": i["kind"], "action": i["action"], "title": i["title"], "question": i["question"],
            "context_hash": i["context_hash"], "approver_roles": i["approver_roles"],
            "next_role": i["approver_roles"][len(i["approvals"])] if sequential else None,
            "approvals": [{"name": a["name"], "decision": a["decision"]} for a in i["approvals"]],
            "task": (i["packet"] or {}).get("task"), "summary": (i["packet"] or {}).get("summary")}


def _out(steps: dict[str, Any], step_id: str) -> dict[str, Any]:
    s = steps.get(step_id) or {}
    return (s.get("outputs") or {}) if s.get("status") == "done" else {}


def _review_row(k: Any, run: dict[str, Any], labels: dict[int, str], own: bool = False) -> dict[str, Any]:
    steps = k.orchestrator.steps(run["id"])
    person = k.sor.person(run["subject"]) or {"display_name": run["subject"], "attrs": {}}
    first_open = next((sid for sid, s in steps.items() if s["status"] not in ("done", "skipped")), None)
    if run["status"] == "completed":
        stage = "Done"
    elif run["status"] in ("closed", "cancelled"):
        stage = "Goals sent back" if steps.get("approve_goals", {}).get("status") == "rejected" else "Stopped"
    else:
        stage = STAGES.get(first_open or "", "In progress")
    goals = _out(steps, "check_goals")
    manager = _out(steps, "manager_rating").get("rating")
    calibrated = _out(steps, "calibrate").get("calibrated_rating")
    final = run["facts"].get("final_rating") if steps.get("publish", {}).get("status") == "done" else None
    return {
        "person_id": run["subject"], "name": person["display_name"], "title": person["attrs"].get("role_title"),
        "run_id": run["id"], "status": run["status"], "stage": stage, "step": first_open,
        "goals": goals.get("goals") or clean_goals(run["inputs"].get("goals")), "weight_total": goals.get("weight_total"),
        "self_review": _out(steps, "self_review").get("self_review"),
        "comments": _out(steps, "collect_feedback").get("comments") or [],
        "summary": _out(steps, "summarise") or None,
        "recency": _out(steps, "recency_check") or None,
        "manager_rating": manager, "calibrated_rating": calibrated,
        "proposed_rating": calibrated or manager,
        "final_rating": final, "final_label": labels.get(int(final)) if final else None,
        "pip_eligible": _out(steps, "compute_final").get("pip_eligible"),
        "acknowledged": steps.get("acknowledge", {}).get("status") == "done",
        "task": _open_item(k, run["id"], own),
    }


def _pip_row(k: Any, run: dict[str, Any]) -> dict[str, Any]:
    steps = k.orchestrator.steps(run["id"])
    person = k.sor.person(run["subject"]) or {"display_name": run["subject"]}
    plan = _out(steps, "plan")
    started = steps.get("initiate", {}).get("status") == "done"
    today = k.clock.today()
    checkins = [{"date": d, "past": d <= today} for d in plan.get("checkins") or []]
    outcome = _out(steps, "check_outcome")
    exit_step = steps.get("exit_handoff", {})
    return {
        "run_id": run["id"], "person_id": run["subject"], "name": person["display_name"], "status": run["status"],
        "reason": run["inputs"].get("reason"), "final_rating": run["inputs"].get("final_rating"),
        "goals": plan.get("goals") or run["inputs"].get("goals") or [],
        "start_date": plan.get("start_date"), "end_date": plan.get("end_date"),
        "checkin_every_days": plan.get("checkin_every_days"), "checkins": checkins,
        "started": started, "checkins_booked": steps.get("schedule_checkins", {}).get("status") == "done",
        "review_booked_for": steps.get("review_meeting", {}).get("scheduled_for"),
        "outcome": outcome.get("outcome_label"),
        "exit_handed_over": exit_step.get("status") == "done",
        "task": _open_item(k, run["id"]),
    }


# ── reads ─────────────────────────────────────────────────────────────────────

# The working notes behind a review: never shown to the person it is about.
WORKING_NOTES = {"comments": [], "summary": None, "recency": None, "manager_rating": None, "calibrated_rating": None,
                 "proposed_rating": None}


def _review_for(viewer: access.Viewer, row: dict[str, Any]) -> dict[str, Any] | None:
    """One review as this person may see it: theirs without the working notes, or one they lead or decide."""
    if row["person_id"] == viewer.person_id:
        task = row["task"]
        if task and task["kind"] == "reserved":                # they see who it waits for, not what is being decided
            task = {**task, "title": "", "question": "", "summary": None}
        return {**row, **WORKING_NOTES, "task": task, "pip_eligible": row["pip_eligible"] if row["final_rating"] else None}
    return row if viewer.follows(row["person_id"], row["run_id"]) else None


@router.get("")
def overview(user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    k = kernel()
    policy = _policy_view(k)
    labels = policy["rating_labels"]
    viewer = access.Viewer(k, user)
    reviews = [_review_row(k, run, labels, own=run["subject"] == viewer.person_id) for run in _latest_runs(k, REVIEW).values()]
    reviews.sort(key=lambda r: r["name"])
    pips = [_pip_row(k, run) for run in _latest_runs(k, PIP).values()]
    if not viewer.sees_everything:
        reviews = [seen for r in reviews if (seen := _review_for(viewer, r))]
        # A plan the person has not been told about yet (HR has not started it) stays out of their view.
        pips = [p for p in pips if (p["started"] if p["person_id"] == viewer.person_id else viewer.follows(p["person_id"], p["run_id"]))]
    me = None
    if viewer.person_id:
        person = k.sor.person(viewer.person_id)
        mine = next((r for r in reviews if r["person_id"] == viewer.person_id), None)
        me = {"person_id": viewer.person_id, "name": person["display_name"] if person else user["name"], "review": mine,
              "pip": next((p for p in pips if p["person_id"] == viewer.person_id), None)}
    return {"policy": policy, "reviews": reviews, "pips": pips, "me": me, "today": k.clock.today()}


@router.post("/goals/check")
def check_goals(body: dict[str, Any] = Body(...), user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    """The live 'weights add to 100' check. Same counts, same pack as the workflow; not logged (a preview)."""
    k = kernel()
    facts = goal_facts(body.get("goals") or [])
    decision = k.pdp.evaluate("performance", {"check": "goals", **facts}, actor=f"human:{user['id']}", audit=False)
    return {"facts": facts, "outputs": decision.outputs, "ok": bool(decision.outputs.get("goals_ok")), "pack": decision.pack_ref}


# ── employee actions ──────────────────────────────────────────────────────────

@router.post("/goals")
def submit_goals(body: dict[str, Any] = Body(...), user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    k = kernel()
    person_id = org.person_for_user(k, user)
    if not person_id:
        raise HTTPException(403, "only an employee can propose their own goals")
    goals = clean_goals(body.get("goals"))
    check = k.pdp.evaluate("performance", {"check": "goals", "enforce": True, **goal_facts(goals)},
                           actor=f"human:{user['id']}")
    if not check.ok:
        raise HTTPException(422, f"These goals don't meet the rules yet: {check.error} ({check.pack_ref} {check.error_rule}).")
    open_run = _latest_runs(k, REVIEW).get(person_id)
    if open_run and open_run["status"] in ("running", "waiting"):
        raise HTTPException(409, "your goals are already with your manager")
    cycle = _pack(k).tables["cycle"]
    run_id = k.orchestrator.start(REVIEW, subject_id=person_id, principal=acting(k, user, person_id),
                                  inputs={"person_id": person_id, "goals": goals, "cycle": cycle["id"], "cycle_name": cycle["name"]})
    return {"run_id": run_id}


# ── any person's turn: hand it to the kernel ─────────────────────────────────

@router.post("/act/{item_id}")
def act(item_id: str, body: dict[str, Any] = Body(...), user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    """A person answers the task or decision in front of them. The kernel checks their role and the
    context hash; this route only adds that an employee task belongs to that employee."""
    k = kernel()
    item = k.queue.get(item_id)
    if not item["run_id"] or k.orchestrator.run(item["run_id"])["workflow"] not in (REVIEW, PIP):
        raise HTTPException(404, "not a performance task")      # other decisions have their own rules and screens
    if item["kind"] == "person_task" and "employee" in item["approver_roles"]:
        if item["packet"].get("subject_id") != org.person_for_user(k, user):
            raise HTTPException(403, "this task belongs to someone else")
    values = dict(body.get("values") or {})
    for field in RATING_FIELDS:
        if values.get(field) not in (None, ""):
            values[field] = int(values[field])
    try:
        decided = k.decide(item_id, user["id"], body.get("decision", "approve"), context_hash=body["context_hash"],
                           note=body.get("note", ""), values=values)
    except QueueError as exc:
        raise HTTPException(exc.status, str(exc)) from exc
    return {"status": decided["status"], "approvals": len(decided["approvals"])}


@router.post("/ask-ai-to-rate")
def ask_ai_to_rate(body: dict[str, Any] = Body(...), user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    """Governance demo: the AI is asked to rate. The kernel refuses (perf.rate is reserved) and logs it."""
    k = kernel()
    run = k.orchestrator.run(body["run_id"])
    agent = Principal(id="agent:performance_review@v1", kind="agent", name="performance agent",
                      on_behalf_of=k.principal(user["id"]))
    result = k.executor.submit(ProposedAction(action="perf.rate", args={"run": run["id"], "rating": "suggested by AI"},
                                              idem_key=f"ai-rate:{run['id']}", run_id=run["id"], subject_id=run["subject"],
                                              workflow=REVIEW, skill="perf.feedback_summary"),
                               agent, k.sor.subject_view(run["subject"]))
    return {"refused": result.outcome == "refused", "status": result.status, "reason": result.reason,
            "policy_versions": result.policy_versions, "audit_seq": result.audit_seq}


# ── HR actions ────────────────────────────────────────────────────────────────

@router.post("/publish")
def publish(body: dict[str, Any] = Body(...), user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    """Publish every calibrated rating that is ready. Each one is its own reserved decision with its own
    receipt; pressing the button twice (or a retried request) finds nothing left to publish."""
    k = kernel()
    published, skipped = [], []
    for item in [i for i in k.queue.list("open") if i["action"] == "perf.final_rating"]:
        run = k.orchestrator.run(item["run_id"])
        steps = k.orchestrator.steps(run["id"])
        rating = _out(steps, "calibrate").get("calibrated_rating") or _out(steps, "manager_rating").get("rating")
        try:
            k.decide(item["id"], user["id"], "approve", context_hash=item["context_hash"], values={"final_rating": int(rating)},
                     note="published from the calibration screen")
            published.append(run["subject"])
        except QueueError as exc:
            if exc.status == 403:
                raise HTTPException(403, str(exc)) from exc
            skipped.append(run["subject"])
    return {"published": published, "skipped": skipped}


@router.post("/pip")
def start_pip(body: dict[str, Any] = Body(...), user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    k = kernel()
    if not {"hr_business_partner", "hr_head"} & set(user["roles"]):
        raise HTTPException(403, "only HR can start an improvement plan")
    person_id = body["person_id"]
    review = _latest_runs(k, REVIEW).get(person_id)
    rating = review and review["facts"].get("final_rating")
    if not rating:
        raise HTTPException(422, "an improvement plan needs a published final rating first")
    open_pip = _latest_runs(k, PIP).get(person_id)
    if open_pip and open_pip["status"] in ("running", "waiting"):
        raise HTTPException(409, "this person already has an improvement plan in progress")
    goals = clean_goals(body.get("goals"))
    facts = goal_facts(goals)
    check = k.pdp.evaluate("performance", {"check": "pip_plan", "start_date": k.clock.today(), "final_rating": int(rating),
                                           "goal_count": facts["goal_count"], "goals_missing_measure": facts["goals_missing_measure"],
                                           "goals_missing_due_date": facts["goals_missing_due_date"]},
                           actor=f"human:{user['id']}")
    if not check.ok:
        raise HTTPException(422, f"Can't start this plan: {check.error} ({check.pack_ref} {check.error_rule}).")
    run_id = k.orchestrator.start(PIP, subject_id=person_id, principal=k.principal(user["id"]),
                                  inputs={"person_id": person_id, "final_rating": int(rating), "goals": goals,
                                          "reason": body.get("reason", ""), "cycle": _pack(k).tables["cycle"]["id"]})
    return {"run_id": run_id}
