"""Workforce planning: plan vs actual vs open requisitions per department, and headcount requests.

* The plan, cost per grade band, request limits and who may ask: policies/workforce.v1.yaml.
* The gap and its cost are computed by that pack (WF-002..WF-004), never here.
* A request is a workflow run (workflows/workforce_request.v1.yaml): the department head then finance
  approve (headcount.approve, reserved); on approval one keyed `requisition.requested` event is recorded.
* This file keeps a request number (HCP-1001) per run in a small table of its own, keyed by the client's
  idempotency key, so a retried "Request headcount" never starts a second run.

People are read through `_org_dimensions`, so the org model can replace today's person attributes later.
The leading underscore keeps the route loader from treating this file as a route module.
"""
from __future__ import annotations

import hashlib
import threading
from collections import defaultdict
from datetime import date
from typing import Any

from apps.api.routes import _org_dimensions as org
from core.db import loads
from core.queue import QueueError
from core.types import Principal, ProposedAction

PACK = "workforce"
WORKFLOW = "workforce_request"
HANDOFF_EVENT = "requisition.requested"
EXIT_IN_PROGRESS = ("running", "waiting", "paused")

SCHEMA = """
CREATE TABLE IF NOT EXISTS workforce_requests (
    id TEXT PRIMARY KEY, idem_key TEXT NOT NULL UNIQUE, run_id TEXT, department TEXT NOT NULL, quarter TEXT NOT NULL,
    grade TEXT NOT NULL, headcount INTEGER NOT NULL, reason TEXT NOT NULL, requested_by TEXT NOT NULL, created_at TEXT NOT NULL
)
"""
_lock = threading.Lock()


class WorkforceError(Exception):
    def __init__(self, message: str, status: int = 400, why: dict[str, Any] | None = None):
        super().__init__(message)
        self.status = status
        self.why = why or {}


def pack(k: Any) -> Any:
    return k.registry.pack(PACK, k.clock.today())


def _ensure(k: Any) -> None:
    with k.store.tx() as conn:
        conn.execute(SCHEMA)


def quarter_of(day: str) -> str:
    d = date.fromisoformat(day)
    return f"{d.year}-Q{(d.month - 1) // 3 + 1}"


def next_quarters(today: str, n: int = 4) -> list[str]:
    d = date.fromisoformat(today)
    year, q = d.year, (d.month - 1) // 3 + 1
    out = []
    for _ in range(n):
        out.append(f"{year}-Q{q}")
        q += 1
        if q > 4:
            year, q = year + 1, 1
    return out


def _role_flags(k: Any, user: dict[str, Any]) -> dict[str, Any]:
    rules = pack(k)
    flags = {"may_view": False, "may_request": False}
    for role in user.get("roles") or []:
        out = rules.evaluate({"role": role}).outputs
        flags["may_view"] = flags["may_view"] or bool(out.get("may_view"))
        flags["may_request"] = flags["may_request"] or bool(out.get("may_request"))
    return {**flags, "pack": rules.ref}


def require_view(k: Any, user: dict[str, Any]) -> dict[str, Any]:
    flags = _role_flags(k, user)
    if not flags["may_view"]:
        roles = pack(k).tables["may_view"]["roles"]
        raise WorkforceError(f"The workforce plan is for {', '.join(r.replace('_', ' ') for r in roles)}. Rule WF-009 in {flags['pack']}.",
                             403, {"rule": "WF-009", "pack": flags["pack"], "needs_roles": roles})
    return flags


def _departments_in_view(k: Any, user: dict[str, Any]) -> list[str]:
    units = user.get("org_units") or []
    planned = list(pack(k).tables["planned_headcount"].keys())
    return [d for d in planned if "*" in units or d in units]


# ── requests ────────────────────────────────────────────────────────────────────

def _requests(k: Any) -> list[dict[str, Any]]:
    _ensure(k)
    return k.store.query("SELECT * FROM workforce_requests ORDER BY id")


def _handoffs(k: Any) -> dict[str, dict[str, Any]]:
    """Requisitions handed to recruitment, by request number (one event per request, by its key)."""
    rows = k.store.query("SELECT * FROM lifecycle_events WHERE event=? ORDER BY seq", (HANDOFF_EVENT,))
    return {r["person_id"]: {**r, "payload": loads(r["payload"], {})} for r in rows}


def request_view(k: Any, row: dict[str, Any], handoffs: dict[str, Any] | None = None) -> dict[str, Any]:
    handoffs = _handoffs(k) if handoffs is None else handoffs
    run = k.orchestrator.run(row["run_id"]) if row["run_id"] else None
    steps = k.orchestrator.steps(row["run_id"]) if row["run_id"] else {}
    cost = (steps.get("cost") or {}).get("outputs") or {}
    item = k.queue.open_for_step(row["run_id"], "approve") if row["run_id"] else None
    approve = steps.get("approve") or {}
    if row["id"] in handoffs:
        state, label = "approved", "Approved: requisition sent to recruitment"
    elif approve.get("status") == "rejected":
        state, label = "turned_down", "Turned down"
    elif item:
        nxt = item["approver_roles"][len(item["approvals"])]
        state, label = "waiting", f"Waiting for {'the department head' if nxt == 'dept_head' else 'finance'}"
    elif run and run["status"] in ("failed", "cancelled", "compensated"):
        state, label = "stopped", "Stopped"
    else:
        state, label = "in_progress", "Being prepared"
    return {
        "id": row["id"], "department": row["department"], "department_name": org.label_of("department", row["department"]),
        "quarter": row["quarter"], "grade": row["grade"], "headcount": row["headcount"], "reason": row["reason"],
        "requested_by": _user_name(k, row["requested_by"]), "requested_at": row["created_at"], "run_id": row["run_id"],
        "cost_inr_per_year": cost.get("request_cost_inr_per_year"), "band": cost.get("band"),
        "state": state, "state_label": label,
        "approvals": [{"name": a["name"], "decision": a["decision"]} for a in (item or {}).get("approvals", [])] or
                     [{"name": n, "decision": "approve"} for n in ((approve.get("outputs") or {}).get("decided_by") or [])],
        "task": {"id": item["id"], "context_hash": item["context_hash"], "next_role": item["approver_roles"][len(item["approvals"])],
                 "question": item["question"]} if item else None,
    }


def _user_name(k: Any, user_id: str) -> str:
    return next((u["name"] for u in k.users() if u["id"] == user_id), user_id)


def list_requests(k: Any, user: dict[str, Any]) -> list[dict[str, Any]]:
    require_view(k, user)
    in_view = set(_departments_in_view(k, user))
    handoffs = _handoffs(k)
    return [request_view(k, r, handoffs) for r in _requests(k) if r["department"] in in_view]


def submit_request(k: Any, user: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    """Ask for headcount. Same idempotency key ⇒ same request, however many times it is sent."""
    flags = _role_flags(k, user)
    if not flags["may_request"]:
        raise WorkforceError(f"Only {', '.join(r.replace('_', ' ') for r in pack(k).tables['may_request']['roles'])} can ask for headcount "
                             f"(rule WF-008 in {flags['pack']}).", 403, {"rule": "WF-008", "pack": flags["pack"]})
    department = str(body.get("department") or "")
    if department not in _departments_in_view(k, user):
        raise WorkforceError("You can only ask for headcount in your own departments.", 403)
    quarter = str(body.get("quarter") or quarter_of(k.clock.today()))
    grade = str(body.get("grade") or "")
    try:
        headcount = int(body.get("headcount"))
    except (TypeError, ValueError):
        raise WorkforceError("How many people? Enter a number.", 422) from None
    reason = str(body.get("reason") or "").strip()[:500]
    check = k.pdp.evaluate(PACK, {"department": department, "quarter": quarter, "grade": grade, "headcount": headcount},
                           actor=f"human:{user['id']}")
    if not check.ok:
        raise WorkforceError(f"{check.error} ({check.pack_ref} {check.error_rule}).", 422)
    key = str(body.get("idempotency_key") or "") or hashlib.sha256(
        f"{user['id']}|{department}|{quarter}|{grade}|{headcount}|{reason}|{k.clock.today()}".encode()).hexdigest()[:24]
    with _lock:
        _ensure(k)
        row = k.store.one("SELECT * FROM workforce_requests WHERE idem_key=?", (key,))
        if row is None:
            count = k.store.one("SELECT COUNT(*) AS n FROM workforce_requests")["n"]
            row = {"id": f"HCP-{1001 + count}", "idem_key": key, "run_id": None, "department": department, "quarter": quarter,
                   "grade": grade, "headcount": headcount, "reason": reason, "requested_by": user["id"], "created_at": k.clock.now_iso()}
            with k.store.tx() as conn:
                conn.execute("INSERT INTO workforce_requests (id, idem_key, run_id, department, quarter, grade, headcount, reason, "
                             "requested_by, created_at) VALUES (?,?,?,?,?,?,?,?,?,?)", tuple(row.values()))
        if row["run_id"] is None:      # first time, or a retry after a crash between saving and starting
            run_id = k.orchestrator.start(WORKFLOW, subject_id=None, principal=k.principal(user["id"]), inputs={
                "request_id": row["id"], "department": department, "department_name": org.label_of("department", department),
                "quarter": quarter, "grade": grade, "headcount": headcount, "reason": reason or "not given"})
            with k.store.tx() as conn:
                conn.execute("UPDATE workforce_requests SET run_id=? WHERE id=?", (run_id, row["id"]))
            row = {**row, "run_id": run_id}
    return request_view(k, row)


def decide(k: Any, user: dict[str, Any], request_id: str, decision: str, context_hash: str, note: str = "") -> dict[str, Any]:
    """A person approves or turns down. The kernel's queue checks the role and the order (dept head, then finance)."""
    _ensure(k)
    row = k.store.one("SELECT * FROM workforce_requests WHERE id=?", (request_id,))
    if not row or not row["run_id"]:
        raise WorkforceError(f"No headcount request {request_id}.", 404)
    item = k.queue.open_for_step(row["run_id"], "approve")
    if item is None:
        raise WorkforceError("This request has already been decided.", 409)
    try:
        k.decide(item["id"], user["id"], decision, context_hash=context_hash, note=note)
    except QueueError as exc:
        raise WorkforceError(str(exc), exc.status) from exc
    return request_view(k, row)


def ask_ai_to_approve(k: Any, user: dict[str, Any], request_id: str) -> dict[str, Any]:
    """Governance demo: the AI is asked to approve headcount. The kernel refuses twice over and logs both."""
    _ensure(k)
    row = k.store.one("SELECT * FROM workforce_requests WHERE id=?", (request_id,))
    if not row or not row["run_id"]:
        raise WorkforceError(f"No headcount request {request_id}.", 404)
    agent = Principal(id="agent:workforce_request@v1", kind="agent", name="workforce agent", on_behalf_of=k.principal(user["id"]))
    result = k.executor.submit(ProposedAction(action="headcount.approve", args={"request": request_id}, idem_key=f"ai-approve:{request_id}",
                                              run_id=row["run_id"], workflow=WORKFLOW, skill="workforce"), agent, None)
    queue_refusal = None
    item = k.queue.open_for_step(row["run_id"], "approve")
    if item:
        try:
            k.queue.decide(item["id"], agent, "approve", context_hash_seen=item["context_hash"])
        except QueueError as exc:
            queue_refusal = {"status": exc.status, "reason": str(exc)}
    return {"refused": result.outcome == "refused", "status": result.status, "reason": result.reason,
            "policy_versions": result.policy_versions, "audit_seq": result.audit_seq, "queue_refusal": queue_refusal}


def requisitions(k: Any) -> list[dict[str, Any]]:
    """For the recruitment module: every approved requisition, once each."""
    return [{"request_id": rid, "at": e["at"], **e["payload"]} for rid, e in _handoffs(k).items()]


# ── the plan ────────────────────────────────────────────────────────────────────

def plan(k: Any, user: dict[str, Any], quarter: str | None = None) -> dict[str, Any]:
    flags = require_view(k, user)
    rules = pack(k)
    today = k.clock.today()
    quarter = quarter or quarter_of(today)
    departments = _departments_in_view(k, user)
    actual: dict[str, int] = defaultdict(int)
    by_id = {}
    for p in org.employees(k):
        by_id[p["id"]] = p
        if org.status_of(p) == "active":
            actual[org.dimension_of(p, "department")] += 1
    exiting: dict[str, int] = defaultdict(int)
    for r in k.store.query("SELECT DISTINCT subject FROM workflow_runs WHERE workflow='exit' AND status IN (?,?,?)", EXIT_IN_PROGRESS):
        p = by_id.get(r["subject"])
        if p and org.status_of(p) == "active":
            exiting[org.dimension_of(p, "department")] += 1
    handoffs = _handoffs(k)
    approved: dict[str, int] = defaultdict(int)
    pending: dict[str, int] = defaultdict(int)
    for r in _requests(k):
        if r["quarter"] != quarter:
            continue
        if r["id"] in handoffs:
            approved[r["department"]] += r["headcount"]
        elif r["run_id"] and k.queue.open_for_step(r["run_id"], "approve"):
            pending[r["department"]] += r["headcount"]
    rows = []
    for dept in departments:
        d = rules.evaluate({"department": dept, "quarter": quarter, "actual": actual[dept], "pending_exits": exiting[dept],
                            "open_requisitions": approved[dept]})
        o = d.outputs
        rows.append({"department": dept, "department_name": org.label_of("department", dept), "planned": o["planned"],
                     "actual": actual[dept], "pending_exits": exiting[dept], "open_requisitions": approved[dept],
                     "pending_requests": pending[dept], "gap": o["gap"], "gap_to_fill": o["gap_to_fill"],
                     "gap_cost_inr_per_year": o["gap_cost_inr_per_year"],
                     "costed_at_grade": rules.tables["gap_costed_at_grade"].get(dept, rules.tables["gap_costed_at_grade"]["default"]),
                     "rule_ids": d.rule_ids})
    t = rules.tables
    return {
        "quarter": quarter, "quarters": next_quarters(today, 4), "policy": rules.ref, "rows": rows,
        "totals": {key: sum(r[key] for r in rows) for key in ("planned", "actual", "pending_exits", "open_requisitions",
                                                              "pending_requests", "gap_to_fill", "gap_cost_inr_per_year")},
        "bands": [{"band": b, "label": t["band_labels"][b], "cost_inr_per_year": c,
                   "grades": [g for g, band in t["grade_band"].items() if band == b]} for b, c in t["band_cost_inr_per_year"].items()],
        "grades": list(t["grade_band"].keys()), "limits": t["request_limits"],
        "may_request": flags["may_request"], "today": today,
    }
