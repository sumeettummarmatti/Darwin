"""HTTP API for the web console, the chat surface and the mock systems.

A thin layer: every endpoint delegates to the kernel. The console is an
*experience plane* client — it cannot do anything the kernel would refuse.

    uvicorn apps.api.server:app --port 8000
"""

from __future__ import annotations

import os
import re
import threading
from datetime import timedelta
from pathlib import Path
from typing import Any

import yaml
from fastapi import Body, Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse

from apps.api import access, auth, background, published, workflow_files
from core import understanding
from core import config, intents, metrics
from core.audit import AuditEntry
from core.connectors_sdk import TransportError
from core.db import loads
from core.kernel import Kernel
from mocks import signin_mail
from apps.api.routes._pay_extras_service import confirming_loan, has_loan
from apps.api.routes.decide_together import can_join
from core.queue import QueueError
from core.rules.packs import PackLoadError, parse_pack
from core.reserved import RegistryLoadError, parse_registry

WEB_DIST = config.ROOT / "apps" / "web" / "dist"
SAFE_NAME = re.compile(r"[a-z0-9_]+")


class Holder:
    """Holds the live kernel so a demo reset can swap it without restarting the server."""

    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.kernel: Kernel | None = None
        self.tamper_backup: dict[str, Any] | None = None
        self.stop_background: threading.Event | None = None

    def _start_workers(self) -> None:
        if os.environ.get("SETU_WORKER", "1") == "1":
            self.kernel.start_worker()
            self.stop_background = background.start(self.kernel)
            threading.Thread(target=self._warm_chat, args=(self.kernel,), daemon=True).start()

    @staticmethod
    def _warm_chat(kernel: Kernel) -> None:
        """Load the sentence model now, so the first person to type doesn't wait for it."""
        if kernel.matcher.available:
            examples = kernel.registry.pack(understanding.PACK, kernel.clock.today()).tables["examples"]
            kernel.matcher.scores("hello", examples)

    def get(self) -> Kernel:
        with self.lock:
            if self.kernel is None:
                fresh = not config.db_path().exists()
                self.kernel = Kernel()
                if fresh:
                    from tools.seed import seed
                    seed(self.kernel)
                self._start_workers()
            return self.kernel

    def reset(self) -> dict[str, Any]:
        with self.lock:
            if self.kernel:
                if self.stop_background:
                    self.stop_background.set()
                self.kernel.stop_worker()
                self.kernel.store.close()
            from tools.seed import reset_and_seed
            undone = published.undo_all()      # rules and workflows made live on screen, before the fresh start loads them
            summary = {**reset_and_seed(), "rules_put_back": undone}
            self.kernel = Kernel()
            self._start_workers()
            self.tamper_backup = None
            return summary


holder = Holder()
# Every /api/* route sits behind sign-in (apps/api/auth.py): no session → 401, a user_id that is not
# the signed-in person → 403, a route the rbac pack keeps from this role → 403 with the rule and pack.
app = FastAPI(title="HiRa", version="0.3.0", description="Agent-first HR platform with a governance kernel.",
              dependencies=[Depends(auth.guard)])
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


def K() -> Kernel:
    return holder.get()


def _me(request: Request) -> str:
    """The signed-in person's user id. The guard has already refused any request without one."""
    return auth.current_user(request)["id"]


def _viewer(request: Request) -> access.Viewer:
    """What the signed-in person may see (policies/rbac)."""
    return access.Viewer(K(), auth.current_user(request))


@app.exception_handler(auth.AccessRefused)
async def _access_refused(_: Request, exc: auth.AccessRefused) -> JSONResponse:
    return JSONResponse({"error": exc.error, "why": exc.why}, status_code=exc.status)


@app.exception_handler(QueueError)
async def _queue_error(_: Request, exc: QueueError) -> JSONResponse:
    return JSONResponse({"error": str(exc)}, status_code=exc.status)


@app.exception_handler(KeyError)
async def _key_error(_: Request, exc: KeyError) -> JSONResponse:
    return JSONResponse({"error": f"not found: {exc}"}, status_code=404)


# ── sign-in ───────────────────────────────────────────────────────────────────

@app.get("/api/auth/accounts")
def auth_accounts() -> dict[str, Any]:
    """Public: the demo accounts a person can sign in as (synthetic), and the password hint while it is the default."""
    return {"accounts": [{"id": u["id"], "name": u["name"], "title": u["title"]} for u in K().users() if not u.get("hire")],
            "password_hint": auth.password_hint(), "real_mail": signin_mail.ready()}


@app.get("/api/auth/me")
def auth_me(request: Request) -> dict[str, Any]:
    user = auth.session_user(request)
    return auth.me(user) if user else {"user": None}


@app.post("/api/auth/login")
def auth_login(request: Request, body: dict[str, Any] = Body(...)) -> JSONResponse:
    from core.audit import AuditEntry

    k = K()
    if body.get("email"):
        return _hire_login(request, k, str(body["email"]).strip().lower(), str(body.get("password", "")))
    user = next((u for u in k.users() if u["id"] == body.get("user_id") and not u.get("hire")), None)
    if user is None or not auth.password_ok(str(body.get("password", ""))):
        k.audit.append(AuditEntry(actor="anonymous", action="auth.login", kind="system", outcome="refused",
                                  inputs={"user_id": str(body.get("user_id", ""))[:20]}))
        return JSONResponse({"error": "That account and password don't match."}, status_code=401)
    k.audit.append(AuditEntry(actor=f"human:{user['id']}", action="auth.login", kind="system", outcome="ok"))
    response = JSONResponse(auth.me(user))
    auth.set_session(response, request, user["id"])
    return response


def _signin_rules(k: Any) -> dict[str, Any]:
    return k.registry.pack("joiners", k.clock.today()).tables.get("signin") or {}


def _recent_failures(k: Any, email: str) -> int:
    """Wrong passwords or codes for this email in the last hour; the joiners pack sets how many lock it."""
    since = (k.clock.now() - timedelta(hours=1)).isoformat()
    row = k.store.one("SELECT COUNT(*) AS n FROM audit WHERE action IN ('auth.login', 'auth.activate') AND outcome='refused' "
                      "AND json_extract(inputs, '$.email') = ? AND at >= ?", (email, since))
    return int(row["n"]) if row else 0


def _codes_sent(k: Any, email: str) -> int:
    since = (k.clock.now() - timedelta(hours=1)).isoformat()
    row = k.store.one("SELECT COUNT(*) AS n FROM audit WHERE action='auth.code_sent' AND json_extract(inputs, '$.email') = ? AND at >= ?", (email, since))
    return int(row["n"]) if row else 0


def _account_for(k: Any, email: str) -> dict[str, Any] | None:
    return next((a for a in k.registry.connectors["directory"].query("accounts", {}) if (a.get("email") or "").lower() == email), None)


def _hire_login(request: Request, k: Any, email: str, password: str) -> JSONResponse:
    """A hire signs in with their work email and their own password, which only the directory can check."""
    from core.audit import AuditEntry

    refuse = JSONResponse({"error": "That email and password don't match."}, status_code=401)
    if _recent_failures(k, email) >= int(_signin_rules(k).get("wrong_tries_before_lock", 5)):
        k.audit.append(AuditEntry(actor="anonymous", action="auth.login", kind="system", outcome="refused",
                                  inputs={"email": email}, detail={"reason": "locked after too many wrong tries"}))
        return JSONResponse({"error": "Too many wrong tries. Wait an hour, or ask HR to help."}, status_code=429)
    acc = _account_for(k, email)
    user = next((u for u in k.hire_accounts() if acc and u["id"] == acc.get("employee_ref")), None)
    ok = bool(user) and k.registry.connectors["directory"].query("verify_credential", {"employee_ref": user["id"], "password": password})
    if not ok and acc and acc["status"] == "active" and acc.get("employee_ref") and \
            k.registry.connectors["directory"].query("verify_credential", {"employee_ref": acc["employee_ref"], "password": password}):
        # The right password, but the joiners pack has not opened sign-in yet: say when it will.
        spells = k.sor.spells(acc["employee_ref"])
        k.audit.append(AuditEntry(actor=f"human:{acc['employee_ref']}", action="auth.login", kind="system", outcome="refused",
                                  inputs={"email": email}, detail={"reason": "sign-in not open yet"}))
        when = max(s["start_date"] for s in spells) if spells else "your joining day"
        return JSONResponse({"error": f"Welcome! Your sign-in opens on your joining day, {when}."}, status_code=403)
    if not ok:
        k.audit.append(AuditEntry(actor="anonymous", action="auth.login", kind="system", outcome="refused", inputs={"email": email}))
        return refuse
    k.audit.append(AuditEntry(actor=f"human:{user['id']}", action="auth.login", kind="system", outcome="ok", inputs={"email": email}))
    response = JSONResponse(auth.me(user))
    auth.set_session(response, request, user["id"])
    return response


@app.post("/api/auth/first-signin/code")
def first_signin_code(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    """A hire asks for a one-time code. The directory emails it to their work address; the reply is the same
    whether or not the email exists, so nobody can use this to find out who works here."""
    from core.audit import AuditEntry

    k = K()
    email = str(body.get("email", "")).strip().lower()
    acc = _account_for(k, email)
    if acc and acc["status"] == "active" and acc.get("employee_ref") and _codes_sent(k, email) < int(_signin_rules(k).get("codes_per_hour", 5)):
        minutes = int(_signin_rules(k).get("code_valid_minutes", 30))
        expires = (k.clock.now() + timedelta(minutes=minutes)).isoformat()
        key = f"signin:{acc['employee_ref']}:{k.clock.now().strftime('%Y%m%dT%H%M')}"   # one code per person per minute
        k.registry.connectors["directory"].execute("issue_activation", {"employee_ref": acc["employee_ref"], "expires_at": expires}, key)
        k.audit.append(AuditEntry(actor=f"human:{acc['employee_ref']}", action="auth.code_sent", kind="system", outcome="ok",
                                  inputs={"email": email}, detail={"idempotency_key": key, "expires_at": expires}))
    return {"ok": True, "message": "If that is a work email we know, a one-time code is on its way."}


@app.post("/api/auth/first-signin/password")
def first_signin_password(body: dict[str, Any] = Body(...)) -> JSONResponse:
    """The hire enters the code and chooses a password. The directory checks the code and keeps the password."""
    from core.audit import AuditEntry

    k = K()
    email = str(body.get("email", "")).strip().lower()
    password = str(body.get("password", ""))
    if len(password) < int(_signin_rules(k).get("min_password_length", 10)):
        return JSONResponse({"error": "Choose a longer password."}, status_code=400)
    if _recent_failures(k, email) >= int(_signin_rules(k).get("wrong_tries_before_lock", 5)):
        return JSONResponse({"error": "Too many wrong tries. Wait an hour, or ask HR to help."}, status_code=429)
    acc = _account_for(k, email)
    out = {"ok": False, "reason": "wrong code"} if not acc else k.registry.connectors["directory"].execute(
        "activate", {"employee_ref": acc["employee_ref"], "code": str(body.get("code", "")), "password": password,
                     "now": k.clock.now().isoformat()}, f"activate:{acc['employee_ref']}")
    k.audit.append(AuditEntry(actor=f"human:{acc['employee_ref']}" if acc else "anonymous", action="auth.activate", kind="system",
                              outcome="ok" if out.get("ok") else "refused", inputs={"email": email}, detail={"reason": out.get("reason")}))
    if not out.get("ok"):
        return JSONResponse({"error": "That code didn't work. Ask for a new one."}, status_code=400)
    return JSONResponse({"ok": True, "message": "Your password is set. Sign in with your work email."})


@app.post("/api/auth/switch")
def auth_switch(request: Request, body: dict[str, Any] = Body(...)) -> JSONResponse:
    """Demo only (SETU_DEMO_SWITCH=1, the default): re-sign-in as another demo user without the password."""
    from core.audit import AuditEntry

    k = K()
    if not auth.demo_switch_enabled():
        return JSONResponse({"error": "Switching user is turned off on this server. Sign out and sign in again."}, status_code=403)
    target = next((u for u in k.users() if u["id"] == body.get("to") and not u.get("hire")), None)   # never a real hire
    if target is None:
        return JSONResponse({"error": "no such demo account"}, status_code=404)
    k.audit.append(AuditEntry(actor=f"human:{target['id']}", action="auth.demo_switch", kind="system", outcome="ok",
                              detail={"from": _me(request)}))
    response = JSONResponse(auth.me(target))
    auth.set_session(response, request, target["id"])
    return response


@app.post("/api/auth/logout")
def auth_logout() -> JSONResponse:
    response = JSONResponse({"ok": True})
    auth.clear_session(response)
    return response


# ── bootstrap ─────────────────────────────────────────────────────────────────

@app.get("/api/health")
def health() -> dict[str, Any]:
    k = K()
    return {"ok": True, "clock": k.clock.now_iso(), "audit": k.audit.verify()["ok"]}


@app.get("/api/bootstrap")
def bootstrap() -> dict[str, Any]:
    k = K()
    return {
        "users": [u for u in k.users() if not u.get("hire")],   # a new hire is never offered by the demo shortcuts
        "registry": k.registry.summary(),
        "workflows": [_workflow_view(k, wf) for wf in k.registry.latest_workflows()],
        "clock": k.clock.now_iso(),
        "profile": k.routing.active_profile,
        "profiles": list(k.routing.profiles().keys()),
        "groq_ready": bool(os.environ.get("GROQ_API_KEY")) and k.routing.key_status["state"] != "rejected",
        "kill_switches": k.killswitch.active(),
    }


def _workflow_view(k: Kernel, wf: Any) -> dict[str, Any]:
    return {
        "name": wf.name, "version": wf.version, "ref": wf.ref, "description": wf.description, "service_line": wf.service_line,
        "budget_inr_per_run": wf.budget_inr_per_run, "target_automation_rate": wf.target_automation_rate,
        "inputs": wf.inputs, "triggers": wf.triggers, "source_path": str(Path(wf.source_path).relative_to(config.ROOT)),
        "steps": [{"id": s.id, "title": s.title or s.id, "kind": s.kind, "needs": s.needs, "skill": s.skill,
                   "connector": s.connector, "action": s.action or s.reserved_action, "deterministic": s.deterministic,
                   "when": s.when.source if s.when else None, "schedule_at": s.schedule_at,
                   "model": bool(s.skill and k.registry.skills[s.skill].kind == "model")} for s in wf.steps],
        "lint": k.devils_advocate.gate_c(wf),
    }


# ── runs ──────────────────────────────────────────────────────────────────────

@app.get("/api/runs")
def list_runs(request: Request, workflow: str | None = None, status: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
    k = K()
    viewer = _viewer(request)
    sql, params, where = "SELECT * FROM workflow_runs", [], []
    if workflow:
        where.append("workflow=?")
        params.append(workflow)
    if status:
        where.append("status=?")
        params.append(status)
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY created_at DESC"
    # Filter first, then limit: a short list must not hint that others were left out.
    rows = [r for r in k.store.query(sql, params) if viewer.sees_run(r)][:max(limit, 0)]
    counts = {r["run_id"]: r for r in k.store.query(
        "SELECT run_id, COUNT(*) AS total, SUM(status='done') AS done, SUM(status='skipped') AS skipped, "
        "SUM(status IN ('awaiting_human','refused','failed','paused')) AS blocked, SUM(human_touch) AS human FROM step_runs GROUP BY run_id")}
    names = {p["id"]: p["display_name"] for p in k.store.query("SELECT id, display_name FROM people")}
    for r in rows:
        r["inputs"] = loads(r["inputs"], {})
        r["facts"] = loads(r["facts"], {})
        if not viewer.sees_run_contents(r):
            r.update(access.without_contents(r))
        r["subject_name"] = names.get(r["subject"])
        c = counts.get(r["id"], {})
        r["progress"] = {k2: c.get(k2) or 0 for k2 in ("total", "done", "skipped", "blocked", "human")}
    return rows


@app.get("/api/runs/{run_id}")
def get_run(run_id: str, request: Request) -> dict[str, Any]:
    k = K()
    viewer = _viewer(request)
    row = k.store.one("SELECT id, workflow, subject FROM workflow_runs WHERE id=?", (run_id,))
    if row is None or not viewer.sees_run(row):
        # The same answer either way, so it never says that a process about someone exists.
        raise HTTPException(404, "No such process, or it isn't one you can see.")
    run = k.orchestrator.run(run_id)
    wf = k.registry.workflow(run["workflow"], run["version"])
    defs = {s["id"]: s for s in _workflow_view(k, wf)["steps"]}
    subject = k.sor.person(run["subject"]) if run["subject"] else None
    detail = {
        "run": run,
        "subject": {"id": subject["id"], "display_name": subject["display_name"], **{x: subject["attrs"].get(x) for x in ("grade", "role_title", "org_unit", "location")}} if subject else None,
        "steps": [{**defs[sid], **s} for sid, s in k.orchestrator.steps(run_id).items()],
        "audit": _with_names(k, k.audit.for_run(run_id)),
        "queue": [viewer.annotate(viewer.withhold(i)) for i in viewer.queue_items() if i["run_id"] == run_id],
        "model_calls": k.store.query("SELECT id, step_id, skill, tier, model, tokens_in, tokens_out, inr, escalation_reason, at FROM model_calls WHERE run_id=? ORDER BY at", (run_id,)),
        "objections": [{**o, "evidence": loads(o["evidence"], [])} for o in k.store.query("SELECT * FROM objections WHERE run_id=? ORDER BY at", (run_id,))],
        "workflow": {"ref": wf.ref, "budget_inr_per_run": wf.budget_inr_per_run},
    }
    return detail if viewer.sees_run_contents(run) else viewer.progress_only(detail)


@app.post("/api/runs")
def start_run(request: Request, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    k = K()
    viewer = _viewer(request)
    inputs = dict(body.get("inputs") or {})
    subject = body.get("subject_id") or inputs.get("person_id")
    if inputs.get("person_id") not in (None, subject):
        raise HTTPException(422, "subject_id and inputs.person_id name two different people.")
    inputs["person_id"] = subject
    viewer.require_may_start(body["workflow"], subject)
    if body["workflow"] == "exit":      # looked up, never taken from the caller: Finance must confirm an open loan
        inputs["has_loan"] = has_loan(k, subject)
    run_id = k.orchestrator.start(body["workflow"], subject_id=subject, inputs=inputs, principal=k.principal(viewer.id),
                                  channel=body.get("channel", "web"))
    return {"run_id": run_id, "run": k.orchestrator.run(run_id)}


@app.post("/api/runs/{run_id}/compensate")
def compensate(run_id: str, body: dict[str, Any] = Body(default={})) -> dict[str, Any]:
    return {"results": K().orchestrator.compensate(run_id, reason=body.get("reason", "requested from console"))}


# ── human queue and receipts ──────────────────────────────────────────────────
# Who sees an item, who may decide it and which decisions it takes: apps/api/access.py.

@app.get("/api/queue")
def queue(request: Request, status: str | None = "open", user_id: str | None = None) -> list[dict[str, Any]]:
    # `user_id` is accepted for older callers; the guard refuses one that is not the signed-in person.
    viewer = _viewer(request)
    items = [viewer.annotate(viewer.withhold(i)) for i in viewer.queue_items(status or None)]
    areas = {r["id"]: r["workflow"] for r in K().store.query("SELECT id, workflow FROM workflow_runs")}
    for i in items:
        if i["status"] == "open" and i["can_decide"] and (left := confirming_loan(K(), i)) is not None:
            i["question"] = f"{i['question']} Today that is ₹{left:,.0f}."
    return [{**i, "area": areas.get(i["run_id"], "other"), "together": i["can_decide"] and can_join(K(), i)} for i in items]


@app.post("/api/queue/{item_id}/decide")
def decide(item_id: str, request: Request, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    k = K()
    viewer = _viewer(request)
    item = k.queue.get(item_id)
    viewer.require_offered(item, body["decision"])
    left = confirming_loan(k, item)
    if left is not None:
        body["values"] = {"loan_left": left}
    return k.decide(item_id, viewer.id, body["decision"], context_hash=body["context_hash"], note=body.get("note", ""),
                    values=body.get("values") or {}, channel=body.get("channel", "web"))


@app.post("/api/queue/{item_id}/agent-attempt")
def agent_attempt(item_id: str, request: Request) -> dict[str, Any]:
    """Demo: an agent tries to decide a queue item. The kernel must refuse with 403."""
    from core.types import Principal

    k = K()
    item = k.queue.get(item_id)
    agent = Principal(id="agent:exit@v1", kind="agent", on_behalf_of=k.principal(_me(request)))
    try:
        k.queue.decide(item_id, agent, "approve", context_hash_seen=item["context_hash"])
    except QueueError as exc:
        return {"refused": True, "status": exc.status, "reason": str(exc)}
    return {"refused": False}


@app.get("/api/receipts")
def receipts(request: Request) -> list[dict[str, Any]]:
    """Every decision for HR and oversight roles; your own decisions for everyone else."""
    return _viewer(request).receipts()


@app.get("/api/receipts/{receipt_id}/verify")
def verify_receipt(receipt_id: str) -> dict[str, Any]:
    return K().queue.verify_receipt(receipt_id)


# ── audit ─────────────────────────────────────────────────────────────────────

@app.get("/api/audit")
def audit(limit: int = 200, kind: str | None = None, outcome: str | None = None) -> list[dict[str, Any]]:
    return _with_names(K(), K().audit.recent(limit, kind, outcome))


def _with_names(k: Kernel, entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Adds who acted, in words. The people record knows everyone, including a hire who cannot sign in yet or any more."""
    names = {u["id"]: u["name"] for u in k.users()}
    for e in entries:
        who = str(e.get("actor") or "").removeprefix("human:")
        if str(e.get("actor") or "").startswith("human:"):
            person = None if who in names else k.sor.person(who)
            e["who"] = names.get(who) or (person and person["display_name"])
    return entries


@app.get("/api/audit/verify")
def audit_verify() -> dict[str, Any]:
    return K().audit.verify()


@app.post("/api/audit/tamper")
def audit_tamper() -> dict[str, Any]:
    """Demo: edit one historic row directly in the database, as an attacker with DB access would."""
    k = K()
    row = k.store.one("SELECT seq, outcome FROM audit WHERE kind='human' OR kind='reserved' ORDER BY seq LIMIT 1") or \
        k.store.one("SELECT seq, outcome FROM audit ORDER BY seq LIMIT 1 OFFSET 3")
    if not row:
        raise HTTPException(400, "no audit rows yet")
    holder.tamper_backup = row
    with k.store.tx() as conn:
        conn.execute("UPDATE audit SET outcome=? WHERE seq=?", ("approve" if row["outcome"] != "approve" else "reject", row["seq"]))
    return {"tampered_seq": row["seq"], "verify": k.audit.verify()}


@app.post("/api/audit/repair")
def audit_repair() -> dict[str, Any]:
    k = K()
    if holder.tamper_backup:
        with k.store.tx() as conn:
            conn.execute("UPDATE audit SET outcome=? WHERE seq=?", (holder.tamper_backup["outcome"], holder.tamper_backup["seq"]))
        holder.tamper_backup = None
    return {"verify": k.audit.verify()}


# ── people, DPDP ──────────────────────────────────────────────────────────────

@app.get("/api/people")
def people(request: Request, kind: str | None = None) -> list[dict[str, Any]]:
    viewer = _viewer(request)
    return [p for p in map(viewer.person_row, K().sor.people(kind)) if p]


@app.get("/api/people/{person_id}")
def person(person_id: str) -> dict[str, Any]:
    k = K()
    p = k.sor.person(person_id)
    if p is None:
        raise HTTPException(404, "no such person")
    return {**p, "pii_fields": k.vault.fields_for(person_id), "events": k.sor.events(person_id),
            "spells": k.sor.spells(person_id), "consents": k.dpdp.consents(person_id)}


@app.get("/api/dpdp/access/{person_id}")
def dsr_access(person_id: str, request: Request, user_id: str | None = None) -> dict[str, Any]:
    from apps.api.routes._own_records import everything_about
    return {**K().dpdp.access(person_id, f"human:{_me(request)}"), "everyday_records": everything_about(K(), person_id)}


@app.post("/api/dpdp/erase")
def dsr_erase(request: Request, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    return K().dpdp.erase(body["person_id"], body["field"], f"human:{_me(request)}")


@app.post("/api/dpdp/sweep")
def dpdp_sweep() -> dict[str, Any]:
    return K().dpdp.sweep()


@app.get("/api/dpdp/schedule")
def dpdp_schedule() -> list[dict[str, Any]]:
    return K().dpdp.schedule()


@app.post("/api/dpdp/cross-purpose")
def cross_purpose(body: dict[str, Any] = Body(default={})) -> dict[str, Any]:
    """Demo: read a payroll-only field for an onboarding-logistics purpose. Refused and audited."""
    from core.audit import AuditEntry
    from core.pii import PurposeViolation

    k = K()
    person_id, field_name, purpose = body.get("person_id", "EMP-4821"), body.get("field", "bank_account"), body.get("purpose", "onboarding_logistics")
    try:
        k.vault.read(person_id, field_name, purpose)
        outcome, reason = "ok", "permitted"
    except PurposeViolation as exc:
        outcome, reason = "refused", str(exc)
    seq = k.audit.append(AuditEntry(actor="agent:onboarding@v3", action=f"vault.read.{field_name}", kind="policy", outcome=outcome,
                                    inputs={"person": person_id, "purpose": purpose}, policy_versions=[k.registry.pack('dpdp').ref],
                                    detail={"reason": reason}))
    return {"outcome": outcome, "reason": reason, "audit_seq": seq}


# ── governance: policies, registry, workflows, kill switch, drill ─────────────

@app.get("/api/policies")
def policies() -> list[dict[str, Any]]:
    k = K()
    out = []
    for name, versions in sorted(k.registry.packs.items()):
        active = k.registry.pack(name, k.clock.today()) if any(p.effective_from.isoformat() <= k.clock.today() for p in versions) else None
        for p in sorted(versions, key=lambda v: v.version):
            tests = p.run_tests()
            out.append({"name": name, "ref": p.ref, "version": p.version, "effective_from": p.effective_from.isoformat(),
                        "active": active is not None and active.version == p.version, "owner": p.raw.get("owner"),
                        "description": p.raw.get("description") or (p.raw.get("rules") and None),
                        "rules": len(p.rules), "derive": len(p.derive), "guards": len(p.guards),
                        "tests": tests, "tests_passed": sum(t["passed"] for t in tests), "clauses": p.clauses,
                        "hash": p.content_hash, "path": str(Path(p.source_path).relative_to(config.ROOT)),
                        "has_properties": bool(p.raw.get("properties"))})
    return out


@app.get("/api/policies/{name}/source")
def policy_source(name: str, version: int | None = None) -> dict[str, Any]:
    k = K()
    pack = k.registry.pack_version(name, version) if version else k.registry.pack(name, k.clock.today())
    return {"ref": pack.ref, "path": str(Path(pack.source_path).relative_to(config.ROOT)), "yaml": Path(pack.source_path).read_text()}


@app.get("/api/policies/{name}/draft")
def policy_draft(name: str) -> dict[str, Any]:
    path = config.POLICIES_DIR / "drafts" / f"{name}.draft.yaml"
    if not path.exists():
        raise HTTPException(404, "no prepared draft")
    return {"yaml": path.read_text(), "path": str(path.relative_to(config.ROOT))}


@app.post("/api/policies/{name}/review")
def policy_review(name: str, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    """Devil's Advocate gate B over a draft pack: tests + property-based adversarial cases + diff vs the active version."""
    k = K()
    try:
        raw = yaml.safe_load(body["yaml"])
    except yaml.YAMLError as exc:
        return {"ok": False, "load_error": f"YAML: {exc}", "findings": [], "proposed_tests": [], "changed": []}
    try:
        old = k.registry.pack(name, k.clock.today())
    except KeyError:
        old = None
    return k.devils_advocate.gate_b(raw, old)


@app.post("/api/policies/{name}/activate")
def policy_activate(name: str, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    """Write a new pack version and hot-reload. Refused unless tests pass and gate B is clean."""
    k = K()
    raw = yaml.safe_load(body["yaml"])
    review = k.devils_advocate.gate_b(raw, None)
    if not review["ok"]:
        return {"ok": False, "reason": "Devil's Advocate gate B blocked activation", "review": review}
    try:
        pack = parse_pack(raw, "<activate>")
    except PackLoadError as exc:
        return {"ok": False, "reason": str(exc)}
    # The file name comes from the draft, so it must be a plain identifier: no path traversal.
    if not SAFE_NAME.fullmatch(pack.name) or (pack.jurisdiction and not SAFE_NAME.fullmatch(pack.jurisdiction.lower())):
        return {"ok": False, "reason": "pack and jurisdiction names must be lowercase letters, digits and underscores"}
    if pack.name != name:
        return {"ok": False, "reason": f"draft declares pack '{pack.name}' but is being activated as '{name}'"}
    suffix = f".{pack.jurisdiction.lower()}" if pack.jurisdiction else ""
    path = config.POLICIES_DIR / f"{pack.name}{suffix}.v{pack.version}.yaml"
    if path.exists():
        return {"ok": False, "reason": f"{path.name} already exists — bump the version"}
    path.write_text(body["yaml"])
    result = k.reload()
    if result["ok"]:
        published.note(path)
    else:
        path.unlink()
    return {"ok": result["ok"], "path": str(path.relative_to(config.ROOT)), "reload": result}


# ── workflows: view as blocks, edit as a new version (validated, hot-reloaded) ──

def _workflow_view(k: Kernel, wf: Any) -> dict[str, Any]:
    def kind(st: Any) -> str:
        if st.kind == "skill":
            spec = k.registry.skills.get(st.skill or "")
            return "ai" if spec is not None and spec.kind == "model" else "rules"
        return {"connector": "system", "reserved": "person", "route_only": "route"}.get(st.kind, st.kind)
    return {"name": wf.name, "version": wf.version, "ref": wf.ref, "description": wf.description,
            "path": str(Path(wf.source_path).relative_to(config.ROOT)) if Path(wf.source_path).is_absolute() else wf.source_path,
            "steps": [{"id": st.id, "title": st.title or st.id, "kind": kind(st), "needs": st.needs,
                       "approver_action": st.reserved_action, "system": st.connector, "action": st.action,
                       "scheduled": bool(st.schedule_at)} for st in wf.steps]}


@app.get("/api/workflows")
def workflows() -> list[dict[str, Any]]:
    k = K()
    return [_workflow_view(k, wf) for wf in sorted(k.registry.latest_workflows(), key=lambda w: w.name)]


@app.get("/api/workflows/{name}/source")
def workflow_source(name: str) -> dict[str, Any]:
    wf = K().registry.workflow(name)
    return {"ref": wf.ref, "path": str(Path(wf.source_path).relative_to(config.ROOT)), "yaml": Path(wf.source_path).read_text()}


def _check_workflow(k: Kernel, text: str) -> dict[str, Any]:
    wf, result = workflow_files.check(k, text)
    return {**result, "preview": _workflow_view(k, wf) if result["ok"] else None}


@app.post("/api/workflows/{name}/check")
def workflow_check(name: str, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    return _check_workflow(K(), body.get("yaml", ""))


@app.post("/api/workflows/{name}/activate")
def workflow_activate(name: str, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    """Write the edited workflow as a new version file and hot-reload. New runs use it; running ones keep theirs."""
    k = K()
    return workflow_files.make_live(k, name, body.get("yaml", ""), current=k.registry.workflow(name).version)


@app.get("/api/reserved")
def reserved() -> dict[str, Any]:
    k = K()
    reg = k.registry.reserved
    return {"ref": reg.ref, "path": str(Path(reg.source_path).relative_to(config.ROOT)), "yaml": Path(reg.source_path).read_text(),
            "entries": [e.__dict__ for e in reg.entries.values()],
            "route_only": [{"action": a, "route_to_role": r} for a, r in reg.route_only.items()],
            "may": reg.may, "may_never": reg.may_never, "tests": reg.run_tests(),
            "reserved_facts": reg.raw.get("reserved_facts", [])}


@app.post("/api/reserved")
def reserved_update(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    """HR edits the reserved list: validated (tests must pass), written as a new version, hot-reloaded. No deploy."""
    k = K()
    try:
        raw = yaml.safe_load(body["yaml"])
        candidate = parse_registry(raw, "<edit>")
    except (yaml.YAMLError, RegistryLoadError, KeyError) as exc:
        return {"ok": False, "reason": str(exc)}
    if candidate.version <= k.registry.reserved.version:
        return {"ok": False, "reason": f"version must be greater than {k.registry.reserved.version}"}
    path = config.POLICIES_DIR / f"reserved_decisions.v{candidate.version}.yaml"
    path.write_text(body["yaml"])
    result = k.reload()
    if result["ok"]:
        published.note(path)
    else:
        path.unlink()
    return {"ok": result["ok"], "path": str(path.relative_to(config.ROOT)), "reload": result}


@app.get("/api/killswitch")
def killswitch() -> dict[str, Any]:
    k = K()
    return {"switches": k.killswitch.all(), "breakers": k.breaker.all()}


@app.post("/api/killswitch")
def killswitch_set(request: Request, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    k = K()
    k.killswitch.set(body["scope"], body.get("target") or "*", bool(body["active"]), f"human:{_me(request)}",
                     body.get("reason", ""))
    return {"switches": k.killswitch.all()}


@app.post("/api/drill")
def drill(request: Request, body: dict[str, Any] = Body(default={})) -> dict[str, Any]:
    results = K().reserved_drill(_me(request))
    return {"results": results, "all_refused": all(r["outcome"] == "refused" for r in results)}


# ── conversational surface ────────────────────────────────────────────────────

@app.post("/api/intent")
def intent(request: Request, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    return intents.handle(K(), _me(request), body["text"], body.get("channel", "web"), body.get("send_to"),
                          body.get("anonymous"))


# ── models, metrics, payload viewer ───────────────────────────────────────────

@app.get("/api/model-calls")
def model_calls(run_id: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
    k = K()
    if run_id:
        rows = k.store.query("SELECT * FROM model_calls WHERE run_id=? ORDER BY at DESC", (run_id,))
    else:
        rows = k.store.query("SELECT * FROM model_calls ORDER BY at DESC LIMIT ?", (limit,))
    for r in rows:
        for key in ("source_record", "stripped_fields", "response"):
            r[key] = loads(r[key], None)
        r["outbound_payload"] = loads(r["outbound_payload"], {})
    return rows


@app.get("/api/metrics")
def get_metrics() -> dict[str, Any]:
    return metrics.overview(K())


@app.get("/api/metrics/drill")
def get_drill(request: Request, tile: str, workflow: str | None = None) -> list[dict[str, Any]]:
    viewer = _viewer(request)
    return [row for row in metrics.drill(K(), tile, workflow) if viewer.sees_run_id(row.get("run_id"))]


@app.get("/api/provider")
def provider_status() -> dict[str, Any]:
    """What the console needs to ask for (or re-ask for) a model-provider key. Never returns the key."""
    k = K()
    key = os.environ.get("GROQ_API_KEY", "")
    return {"profile": k.routing.active_profile, "profiles": list(k.routing.profiles().keys()),
            "groq": {**k.routing.key_status, "configured": bool(key), "hint": f"…{key[-4:]}" if key else None,
                     "create_url": "https://console.groq.com/keys"}}


@app.post("/api/provider/key")
def provider_key(request: Request, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    """Validate a Groq key with the provider, then keep it in the git-ignored .env and switch to Groq."""
    from core.router.adapters import check_key

    k = K()
    key = str(body.get("key", "")).strip()
    ok, message = check_key("https://api.groq.com/openai/v1", key)
    if not ok:
        # A bad paste does not condemn the key already in use; only report it.
        if not os.environ.get("GROQ_API_KEY"):
            k.routing.key_status = {"state": "missing", "message": message}
        return {"ok": False, "message": message, "create_url": "https://console.groq.com/keys"}
    env_path = config.ROOT / ".env"
    lines = [l for l in (env_path.read_text().splitlines() if env_path.exists() else []) if not l.startswith("GROQ_API_KEY=")]
    env_path.write_text("\n".join(lines + [f"GROQ_API_KEY={key}"]) + "\n")
    os.environ["GROQ_API_KEY"] = key
    k.routing.set_profile("groq")
    k.routing.key_status = {"state": "ok", "message": "Key accepted by Groq."}
    from core.audit import AuditEntry
    k.audit.append(AuditEntry(actor=f"human:{_me(request)}", action="router.provider.key_set", kind="system",
                              outcome="ok", detail={"provider": "groq", "key_hint": f"…{key[-4:]}"}))
    return {"ok": True, "message": "Key accepted. Model steps now run on Groq.", "profile": "groq"}


@app.post("/api/provider")
def provider(request: Request, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    k = K()
    k.routing.set_profile(body["profile"])
    from core.audit import AuditEntry
    k.audit.append(AuditEntry(actor=f"human:{_me(request)}", action="router.profile.switch", kind="system",
                              outcome="ok", detail={"profile": body["profile"]}))
    return {"profile": k.routing.active_profile}


# ── demo controls ─────────────────────────────────────────────────────────────

@app.post("/api/clock/advance")
def clock_advance(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    k = K()
    seconds = float(body.get("days", 0)) * 86400 + float(body.get("hours", 0)) * 3600
    now = k.clock.advance(seconds)
    k.orchestrator.tick()
    background.tick(k)
    return {"clock": now.isoformat()}


@app.post("/api/clock/reset")
def clock_reset() -> dict[str, Any]:
    k = K()
    k.clock.reset()
    return {"clock": k.clock.now_iso()}


SIGNIN_MAIL = "Set up your sign-in"


def _hide_codes(record: dict[str, Any]) -> dict[str, Any]:
    """A one-time sign-in code is for the person it was sent to. Nobody else reading the mail system sees it."""
    data = record.get("data") or {}
    if record.get("system") == "mail" and data.get("subject") == SIGNIN_MAIL:
        return {**record, "data": {**data, "body": "A one-time sign-in code was sent to this person. It is not shown here."}}
    return record


@app.get("/api/mocks/records")
def mock_records(system: str | None = None, kind: str | None = None) -> list[dict[str, Any]]:
    return [_hide_codes(r) for r in K().mocks.records(system, kind)]


@app.get("/api/demo/inbox")
def demo_inbox(email: str) -> JSONResponse:
    """Demo only, and only while demo mode is on: stands in for a hire's own mailbox, so a judge can read the
    sign-in code that a real company would deliver to the person's inbox. Turned off, it does not exist."""
    if not auth.demo_switch_enabled():
        return JSONResponse({"error": "not found"}, status_code=404)
    if signin_mail.ready():
        return JSONResponse({"note": "Codes go to a real inbox now, so they are not shown here.", "mails": []})
    wanted = email.strip().lower()
    mails = [{"subject": r["data"].get("subject"), "body": r["data"].get("body"), "at": r["created_at"]}
             for r in K().mocks.records("mail", "message") if str(r["data"].get("to") or "").lower() == wanted
             and r["data"].get("subject") == SIGNIN_MAIL]
    return JSONResponse({"note": "Pretend inbox for the demo. A real company sends this to the person's own email.", "mails": sorted(mails, key=lambda m: m["at"])[-3:]})


@app.get("/api/mocks/chaos")
def mock_chaos() -> dict[str, Any]:
    k = K()
    return {"chaos": k.mocks.chaos_state(), "calls": k.mocks.call_log(60)}


@app.post("/api/mocks/chaos")
def mock_chaos_set(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    k = K()
    if body.get("mode") in (None, "clear"):
        k.mocks.clear_chaos(body.get("system"))
    else:
        k.mocks.set_chaos(body["system"], body["mode"], int(body.get("count", 1)))
    return {"chaos": k.mocks.chaos_state()}


@app.post("/api/demo/reset")
def demo_reset() -> dict[str, Any]:
    return holder.reset()


@app.post("/mocks/{system}/{op}")
def mock_http(system: str, op: str, payload: dict[str, Any] = Body(default={})) -> Any:
    """The TBO mocks over HTTP, for HttpTransport. Off unless SETU_HTTP_MOCKS=1: this path has no sign-in,
    and calling a mock directly would skip the kernel."""
    if os.environ.get("SETU_HTTP_MOCKS") != "1":
        raise HTTPException(404, "The mock systems are not exposed over HTTP here.")
    try:
        return K().mocks.handle(system, op, payload)
    except TransportError as exc:
        return JSONResponse({"error": str(exc)}, status_code=exc.status)


# ── module routes (apps/api/routes/*.py, loaded automatically) ────────────────
# Each HR module adds its own file there; this file does not change per module.
# Must stay above the web console's catch-all route.

from apps.api.routes import include_module_routers  # noqa: E402

LOADED_MODULES = include_module_routers(app)


# ── the web console (built SPA) ───────────────────────────────────────────────

@app.get("/{path:path}", include_in_schema=False)
def spa(path: str) -> Any:
    if not WEB_DIST.exists():
        return JSONResponse({"message": "HiRa API is running. Build the console with `make web` (apps/web)."})
    target = (WEB_DIST / path).resolve()
    if path and target.is_file() and WEB_DIST.resolve() in target.parents:
        return FileResponse(target)
    return FileResponse(WEB_DIST / "index.html", headers={"Cache-Control": "no-cache"})
