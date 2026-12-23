"""Exit v2: exit cases, clearance task cards, the F&F clock and its reminders.

The process itself is `workflows/exit.v2.yaml`. Every number (lead time, F&F target, amber day, delay and
involuntary reasons, who is reminded) is in `policies/exit_clearance.v1.yaml`. This file only:

* keeps a case number (EXC-1001) per exit run, in a small table of its own;
* turns the run's state into task cards, a dashboard and a timeline;
* records "can't complete" with a reason (the human queue has no "blocked" state: see docs/CORE_REQUESTS.md);
* sends F&F reminders and escalations through the kernel (mail connector, one idempotency key per task per day).

"Done" on a card is a reserved decision made through the kernel's human queue, so it gets a receipt and the
queue enforces the role (IT, Admin, HR Ops, Payroll). Nothing here talks to an outside system directly.
The leading underscore keeps the route loader from treating this file as a route module.
"""

from __future__ import annotations

import csv
import io
import threading
from datetime import datetime, timedelta, timezone
from typing import Any

from apps.api.routes._pay_extras_service import has_loan
from core.audit import AuditEntry
from core.clock import COMPANY_ZONE, parse_ts
from core.db import loads
from core.types import ProposedAction

from apps.api.routes import _state_rules_service as state_rules

PACK = "exit_clearance"
WORKFLOW = "exit"
FNF_STEP = "payroll_sign_off"          # the F&F sign-off step in workflows/exit.v2.yaml
ENDED = ("closed", "cancelled", "compensated", "failed")

# Display names only (what a person reads). Who may act comes from the reserved registry.
ROLE_NAMES = {"it_lead": "IT", "admin_ops": "Admin", "hr_ops": "HR Ops", "finance_controller": "Payroll",
              "hr_head": "HR Head", "legal": "Legal", "reporting_manager": "the manager", "hr_business_partner": "HR",
              "ethics_officer": "the ethics officer"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS exit_v2_cases (
    id TEXT PRIMARY KEY, run_id TEXT NOT NULL UNIQUE, person_id TEXT NOT NULL, exit_type TEXT NOT NULL,
    reason TEXT, created_by TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS exit_v2_task_notes (      -- "can't complete" acknowledgements, and letters sent
    key TEXT PRIMARY KEY, case_id TEXT NOT NULL, task TEXT NOT NULL, status TEXT NOT NULL,
    reason TEXT, reason_text TEXT, by_user TEXT NOT NULL, at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS exit_v2_nudges (           -- F&F reminders and escalations that were sent
    key TEXT PRIMARY KEY, case_id TEXT NOT NULL, task TEXT NOT NULL, kind TEXT NOT NULL, day TEXT NOT NULL,
    roles TEXT NOT NULL, at TEXT NOT NULL
);
"""

_sweep_lock = threading.Lock()


def _office_day(at: str | None) -> str:
    """The day in India of a stored (UTC) time."""
    return parse_ts(at).astimezone(COMPANY_ZONE).date().isoformat() if at else ""


class ExitError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


# ── storage ─────────────────────────────────────────────────────────────────────

def ensure_tables(k: Any) -> None:
    with k.store.tx() as conn:
        for statement in SCHEMA.split(";"):
            if statement.strip():
                conn.execute(statement)


def pack(k: Any) -> Any:
    return k.registry.pack(PACK, k.clock.today())


def clearance_steps(k: Any) -> list[str]:
    return list(pack(k).tables["clearance_tasks"].keys())


def task_steps(k: Any) -> list[str]:
    return clearance_steps(k) + [FNF_STEP]


def _case_row(k: Any, case_id: str) -> dict[str, Any]:
    ensure_tables(k)
    row = k.store.one("SELECT * FROM exit_v2_cases WHERE id=?", (case_id,))
    if not row:
        raise ExitError(f"no exit case {case_id}", 404)
    return row


def _user_name(k: Any, user_id: str | None) -> str:
    user = next((u for u in k.users() if u["id"] == user_id), None)
    return user["name"] if user else (user_id or "someone")


def _team_of(k: Any, step_id: str) -> str:
    tasks = pack(k).tables["clearance_tasks"]
    if step_id in tasks:
        return tasks[step_id]["team"]
    return "Payroll" if step_id == FNF_STEP else step_id


def _task_label(k: Any, step_id: str) -> str:
    tasks = pack(k).tables["clearance_tasks"]
    if step_id in tasks:
        return tasks[step_id]["task"]
    return "Sign off the full and final settlement" if step_id == FNF_STEP else step_id


def _action_of(k: Any, run: dict[str, Any], step_id: str) -> str:
    return k.registry.workflow(run["workflow"], run["version"]).step(step_id).reserved_action


def _roles_for(k: Any, action: str) -> list[str]:
    entry = k.registry.reserved.entries.get(action)
    return list(entry.approver_role) if entry else []


# ── starting a case ─────────────────────────────────────────────────────────────

def start_case(k: Any, *, user_id: str, person_id: str, exit_type: str = "voluntary", reason: str | None = None,
               evidence_note: str = "", proposed_last_day: str | None = None, letter_text: str = "",
               requested_last_day: str | None = None) -> dict[str, Any]:
    """Open an exit case. One open case per person: a retry or double click returns the case already open."""
    adopt_exits(k)                                     # so a resignation already sent in chat is found, not repeated
    user = k.principal(user_id)
    may_start = pack(k).tables["may_start_exit"]["roles"]
    if not set(may_start) & set(user.roles):
        raise ExitError(f"only {', '.join(ROLE_NAMES.get(r, r) for r in may_start)} can start an exit", 403)
    person = k.sor.person(person_id)
    if not person or person["kind"] != "employee":
        raise ExitError("pick an employee to start an exit for", 404)

    for row in k.store.query("SELECT * FROM exit_v2_cases WHERE person_id=? ORDER BY created_at DESC", (person_id,)):
        if k.orchestrator.run(row["run_id"])["status"] not in ENDED + ("completed",):
            return {**case_view(k, row), "already_open": True}

    decision = pack(k).evaluate({"exit_type": exit_type, "reason": reason, "evidence_note_chars": len(evidence_note or "")})
    if not decision.ok:
        raise ExitError(decision.error or "this case does not meet the exit rules")

    inputs: dict[str, Any] = {"person_id": person_id, "exit_type": exit_type, "letter_text": letter_text or "",
                              "requested_last_day": requested_last_day, "has_loan": has_loan(k, person_id)}
    if exit_type == "involuntary":
        inputs.update({"reason": reason, "evidence_note": evidence_note})
        if proposed_last_day:
            inputs["proposed_last_day"] = proposed_last_day
    event = "exit.involuntary_raised" if exit_type == "involuntary" else "exit.resignation_submitted"
    run_id = k.orchestrator.start(WORKFLOW, subject_id=person_id, inputs=inputs, principal=user, tags=[event])
    with k.store.tx() as conn:
        count = conn.execute("SELECT COUNT(*) FROM exit_v2_cases").fetchone()[0]
        case_id = f"EXC-{1001 + count}"
        conn.execute("INSERT INTO exit_v2_cases (id, run_id, person_id, exit_type, reason, created_by, created_at) "
                     "VALUES (?,?,?,?,?,?,?)", (case_id, run_id, person_id, exit_type, reason, user_id, k.clock.now_iso()))
    return case_view(k, _case_row(k, case_id))


HANDOFF_EVENT = "exit.involuntary_requested"     # recorded by the pip workflow when an improvement plan ends in exit


def pending_handoffs(k: Any) -> list[dict[str, Any]]:
    """Improvement plans that ended in "exit" and have no exit case yet.

    The pip workflow only records the hand-off; it never starts an exit. HR starts the involuntary case from
    here (reason prefilled as performance), and discipline.terminate (HR Head, then Legal) still decides it.
    """
    ensure_tables(k)
    out = []
    for e in k.store.query("SELECT * FROM lifecycle_events WHERE event=? ORDER BY seq", (HANDOFF_EVENT,)):
        if k.store.one("SELECT id FROM exit_v2_cases WHERE person_id=? AND created_at>=?", (e["person_id"], e["at"])):
            continue
        if any(h["person_id"] == e["person_id"] for h in out):
            continue
        person = k.sor.person(e["person_id"]) or {"display_name": e["person_id"], "attrs": {}}
        payload = loads(e["payload"], {})
        out.append({"person_id": e["person_id"], "employee": person["display_name"], "role_title": person["attrs"].get("role_title"),
                    "requested_at": e["at"], "source": payload.get("source"), "pip_run": payload.get("pip_run"),
                    "exit_type": "involuntary", "reason": "performance",
                    "evidence_note": "The improvement plan closed with the outcome: exit. See the plan's record for the goals, "
                                     "reviews and the people who decided it."})
    return out


# ── reading a case ──────────────────────────────────────────────────────────────

def _latest_item(k: Any, run_id: str, step_id: str) -> dict[str, Any] | None:
    return k.store.one("SELECT * FROM human_queue WHERE run_id=? AND step_id=? ORDER BY created_at DESC LIMIT 1",
                       (run_id, step_id))


def _blocked_note(k: Any, case_id: str, task: str) -> dict[str, Any] | None:
    return k.store.one("SELECT * FROM exit_v2_task_notes WHERE case_id=? AND task=? AND status='blocked' "
                       "ORDER BY at DESC LIMIT 1", (case_id, task))


def _hours_since(k: Any, iso: str) -> int:
    return max(int((k.clock.now() - parse_ts(iso)).total_seconds() // 3600), 0)


def _task_state(k: Any, case: dict[str, Any], run: dict[str, Any], steps: dict[str, Any], step_id: str) -> dict[str, Any]:
    sr = steps[step_id]
    item = _latest_item(k, run["id"], step_id)
    card: dict[str, Any] = {"task": step_id, "team": _team_of(k, step_id), "label": _task_label(k, step_id),
                            "roles": _roles_for(k, _action_of(k, run, step_id)), "opened_at": item["created_at"] if item else None}
    if sr["status"] == "done":
        outputs = sr["outputs"] or {}
        card.update(state="done", done_at=sr["finished_at"],
                    done_by=", ".join(_user_name(k, u) for u in outputs.get("decided_by") or []))
    elif sr["status"] == "awaiting_human":
        note = _blocked_note(k, case["id"], step_id)
        if note and item and note["at"] >= item["created_at"]:
            label = pack(k).evaluate({"delay_reason": note["reason"], "delay_text": note["reason_text"] or ""}).outputs
            card.update(state="blocked", reason=note["reason"], reason_label=label.get("delay_reason_label", note["reason"]),
                        reason_text=note["reason_text"], blocked_by=_user_name(k, note["by_user"]), blocked_at=note["at"])
        else:
            card.update(state="open")
        card.update(queue_id=item["id"] if item else None)
    elif sr["status"] in ("skipped", "rejected", "cancelled"):
        card.update(state="not_needed")
    elif step_id == FNF_STEP:
        card.update(state="locked")
    else:
        card.update(state="not_open_yet")
    return card


def _waiting_on(k: Any, run: dict[str, Any]) -> list[str]:
    """Who the run waits for right now, from its open queue items (next role in a sequential approval)."""
    names = []
    for item in k.store.query("SELECT * FROM human_queue WHERE run_id=? AND status='open' ORDER BY created_at", (run["id"],)):
        roles = loads(item["approver_roles"], [])
        done = len(loads(item["approvals"], []))
        entry = k.registry.reserved.entries.get(item["action"] or "")
        if entry and entry.mode == "sequential" and done < len(roles):
            roles = [roles[done]]
        names.append(" or ".join(ROLE_NAMES.get(r, r.replace("_", " ")) for r in roles))
    return names


def case_view(k: Any, case: dict[str, Any]) -> dict[str, Any]:
    run = k.orchestrator.run(case["run_id"])
    steps = k.orchestrator.steps(case["run_id"])
    subject = k.sor.person(case["person_id"]) or {"display_name": case["person_id"], "attrs": {}}
    lwd = run["facts"].get("last_working_day")
    fnf = steps.get(FNF_STEP) or {}
    signed_on = fnf.get("finished_at", "")[:10] if fnf.get("status") == "done" else None
    rules = pack(k)
    # The F&F target comes from the employee's state (policies/state_rules, the version in force on the last
    # working day); without a known state, the company default in exit_clearance applies.
    fnf_rule = state_rules.fnf_rule_for(k, case["person_id"], lwd)
    decision = rules.evaluate({"last_working_day": lwd, "today": k.clock.today(), "fnf_signed_on": signed_on,
                               "exit_type": case["exit_type"], "reason": case["reason"],
                               "evidence_note_chars": len(run["inputs"].get("evidence_note") or ""),
                               "fnf_days": fnf_rule["days"] if fnf_rule else None})
    out = decision.outputs
    tasks = [_task_state(k, case, run, steps, s) for s in task_steps(k)]
    ended = run["status"] in ENDED
    fnf_status = "ended" if ended and not signed_on else (out.get("fnf_status") or "not_started")

    view: dict[str, Any] = {
        "id": case["id"], "run_id": case["run_id"], "person_id": case["person_id"],
        "employee": subject["display_name"], "role_title": subject["attrs"].get("role_title"),
        "org_unit": subject["attrs"].get("org_unit"),
        "exit_type": case["exit_type"], "reason": case["reason"], "reason_label": out.get("reason_label"),
        "started_by": "The employee, in chat" if case["created_by"] == "chat" else _user_name(k, case["created_by"]), "started_at": case["created_at"],
        "last_working_day": lwd, "clearance_opens_on": out.get("clearance_opens_on"),
        "fnf_due_on": out.get("fnf_due_on"), "fnf_signed_on": signed_on, "fnf_done": bool(signed_on),
        "fnf_target_days": out.get("fnf_target_days"), "fnf_rule": fnf_rule,
        "fnf_status": fnf_status, "days_after_last_day": out.get("days_after_last_day"),
        "send_reminder": bool(out.get("send_reminder")) and not ended, "escalate": bool(out.get("escalate")) and not ended,
        "run_status": run["status"], "ended": ended, "open": not signed_on and not ended,
        "tasks": tasks, "waiting_on": _waiting_on(k, run), "policy": rules.ref, "rule_ids": decision.rule_ids,
    }
    letters = (steps.get("draft_letters") or {})
    if letters.get("status") == "done":
        sent = k.store.one("SELECT * FROM exit_v2_task_notes WHERE case_id=? AND task='letters' AND status='sent'", (case["id"],))
        view["letters"] = {**(letters["outputs"] or {}), "sent": bool(sent), "sent_by": _user_name(k, sent["by_user"]) if sent else None,
                           "sent_at": sent["at"] if sent else None}
    view["stage"] = _stage(view, run, steps)
    view["why"] = _why(k, view, lwd)
    view["delay_reasons"] = sorted({t["reason"] for t in tasks if t["state"] == "blocked"})
    return view


def _stage(view: dict[str, Any], run: dict[str, Any], steps: dict[str, Any]) -> str:
    if run["status"] in ENDED:
        return "Stopped: the exit was not approved" if any(s["status"] == "rejected" for s in steps.values()) else "Stopped"
    if steps["accept_resignation"]["status"] == "awaiting_human":
        return "Resignation waiting to be accepted"
    if steps["terminate"]["status"] == "awaiting_human":
        return f"Termination waiting for {view['waiting_on'][0]}" if view["waiting_on"] else "Termination waiting for approval"
    if steps["notice_buyout"]["status"] == "awaiting_human":
        return "Notice buyout waiting for the HR Head"
    tasks = {t["task"]: t for t in view["tasks"]}
    clearance = [t for name, t in tasks.items() if name != FNF_STEP]
    if all(t["state"] == "not_open_yet" for t in clearance):
        return f"Clearance opens on {view['clearance_opens_on']}" if view["clearance_opens_on"] else "Being prepared"
    done = sum(1 for t in clearance if t["state"] == "done")
    if done < len(clearance):
        return f"Clearance: {done} of {len(clearance)} teams done"
    if not view["fnf_done"]:
        return "Waiting for Payroll to sign off F&F"
    letters = view.get("letters")
    if letters and not letters["sent"]:
        return "F&F signed. Letters ready for HR to send"
    return "Closed" if run["status"] == "completed" else "F&F signed. Finishing off"


def _why(k: Any, view: dict[str, Any], lwd: str | None) -> str:
    """One line: what this case waits on, and for how long since the F&F clock started."""
    if not view["open"]:
        return ""
    clock_start = None
    if lwd:
        clock_start = (datetime.fromisoformat(lwd).replace(tzinfo=timezone.utc) + timedelta(days=1)).isoformat()
    waiting = [t for t in view["tasks"] if t["state"] in ("open", "blocked")]
    if waiting:
        t = waiting[0]
        since = max(filter(None, [t.get("opened_at"), clock_start])) if clock_start and k.clock.now_iso() > clock_start else t.get("opened_at")
        hours = _hours_since(k, since) if since else 0
        what = t["reason_label"].lower() if t["state"] == "blocked" else ("sign-off not done yet" if t["task"] == FNF_STEP else "no update yet")
        if t["state"] == "blocked" and t.get("reason_text"):
            what += f" ({t['reason_text']})"
        more = f" (+{len(waiting) - 1} more)" if len(waiting) > 1 else ""
        return f"Waiting {hours} hours on {t['team']}: {what}{more}"
    if view["waiting_on"]:
        return f"Waiting on {view['waiting_on'][0]}"
    return view["stage"]


def adopt_exits(k: Any) -> None:
    """Every exit is a case, however it began. A resignation sent in chat starts the process without this screen,
    so it is given a case here; run_id is unique, so looking twice makes one case."""
    ensure_tables(k)
    for run in k.store.query("SELECT id, version, subject, inputs, created_at FROM workflow_runs WHERE workflow=? AND subject IS NOT NULL "
                             "AND id NOT IN (SELECT run_id FROM exit_v2_cases) ORDER BY created_at", (WORKFLOW,)):
        if not any(s.id == "open_clearance" for s in k.registry.workflow(WORKFLOW, run["version"]).steps):
            continue                                   # a run from before clearance cards existed
        inputs = loads(run["inputs"], {})
        with k.store.tx() as conn:
            count = conn.execute("SELECT COUNT(*) FROM exit_v2_cases").fetchone()[0]
            conn.execute("INSERT OR IGNORE INTO exit_v2_cases (id, run_id, person_id, exit_type, reason, created_by, created_at) VALUES (?,?,?,?,?,?,?)",
                         (f"EXC-{1001 + count}", run["id"], run["subject"], inputs.get("exit_type") or "voluntary", inputs.get("reason"), "chat", run["created_at"]))


def list_cases(k: Any) -> list[dict[str, Any]]:
    adopt_exits(k)
    return [case_view(k, row) for row in k.store.query("SELECT * FROM exit_v2_cases ORDER BY id")]


def case_detail(k: Any, case_id: str) -> dict[str, Any]:
    case = _case_row(k, case_id)
    run = k.orchestrator.run(case["run_id"])
    view = case_view(k, case)
    inputs = run["inputs"]
    if case["exit_type"] == "involuntary":
        view["evidence_note"] = inputs.get("evidence_note")
    view["timeline"] = timeline(k, case)
    return view


# ── dashboard ───────────────────────────────────────────────────────────────────

SEVERITY = {"breached": 0, "amber": 1, "on_time": 2, "not_started": 3, "ended": 4}


def dashboard(k: Any) -> dict[str, Any]:
    cases = list_cases(k)
    open_cases = [c for c in cases if c["open"]]
    signed = [c for c in cases if c["fnf_done"]]
    on_time = [c for c in signed if c["fnf_status"] == "on_time"]
    rules = pack(k)
    reasons = {code: {"reason": code, "label": label, "count": 0} for code, label in rules.tables["delay_reasons"].items()}
    for c in open_cases:
        for t in c["tasks"]:
            if t["state"] == "blocked" and t["reason"] in reasons:
                reasons[t["reason"]]["count"] += 1
    rows = sorted(cases, key=lambda c: (c["fnf_done"], SEVERITY.get(c["fnf_status"], 5), c["last_working_day"] or "9999"))
    return {
        "as_of": k.clock.now_iso(),
        "policy": rules.ref,
        "targets": {"fnf_target_days": rules.tables["fnf_target_days"]["default"],
                    "fnf_amber_day": rules.tables["fnf_amber_day"]["default"]},
        "cards": {
            "open_exits": len(open_cases),
            "fnf_signed": len(signed),
            "fnf_on_time_pct": round(100 * len(on_time) / len(signed)) if signed else None,
            "avg_days_to_fnf": round(sum(c["days_after_last_day"] for c in signed) / len(signed), 1) if signed else None,
            "breached": sum(1 for c in open_cases if c["fnf_status"] == "breached"),
            "amber": sum(1 for c in open_cases if c["fnf_status"] == "amber"),
        },
        "delay_reasons": sorted(reasons.values(), key=lambda r: -r["count"]),
        "rows": [_row(c) for c in rows],
    }


def _row(c: dict[str, Any]) -> dict[str, Any]:
    return {key: c[key] for key in ("id", "employee", "role_title", "exit_type", "reason_label", "last_working_day",
                                    "fnf_due_on", "fnf_signed_on", "fnf_done", "fnf_status", "days_after_last_day",
                                    "fnf_target_days", "fnf_rule", "stage", "why", "delay_reasons", "open", "ended")} | \
        {"tasks": {t["task"]: t["state"] for t in c["tasks"]}}


STATUS_WORDS = {"on_time": "On time", "amber": "Amber", "breached": "Breached", "not_started": "Before last day", "ended": "Stopped"}


def dashboard_csv(k: Any) -> str:
    data = dashboard(k)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Case", "Employee", "Type", "Reason", "Last working day", "F&F due", "F&F signed", "F&F status",
                     "Days after last day", "Stage", "Why", "IT", "Admin", "HR Ops", "Payroll"])
    for r in data["rows"]:
        writer.writerow([_cell(v) for v in (
            r["id"], r["employee"], r["exit_type"], r["reason_label"] or "", r["last_working_day"] or "", r["fnf_due_on"] or "",
            r["fnf_signed_on"] or "", STATUS_WORDS.get(r["fnf_status"], r["fnf_status"]), r["days_after_last_day"] if r["days_after_last_day"] is not None else "",
            r["stage"], r["why"], *(r["tasks"].get(t, "") for t in ("clearance_it", "clearance_admin", "clearance_hr_ops", FNF_STEP)))])
    return buf.getvalue()


def _cell(value: Any) -> str:
    """Spreadsheet-safe text: a cell must never start a formula."""
    text = str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@") else text


# ── task cards ──────────────────────────────────────────────────────────────────

def my_tasks(k: Any, user_id: str) -> dict[str, Any]:
    user = k.principal(user_id)
    cards = []
    for case in list_cases(k):
        if case["ended"]:
            continue
        for t in case["tasks"]:
            if not set(t["roles"]) & set(user.roles) or t["state"] in ("not_needed", "not_open_yet"):
                continue
            if t["state"] == "done" and not case["open"]:
                continue
            cards.append({**t, "case_id": case["id"], "employee": case["employee"], "role_title": case["role_title"],
                          "last_working_day": case["last_working_day"], "fnf_status": case["fnf_status"],
                          "days_after_last_day": case["days_after_last_day"], "why": case["why"]})
    order = {"blocked": 0, "open": 1, "locked": 2, "done": 3}
    cards.sort(key=lambda c: (order.get(c["state"], 4), c["last_working_day"] or "9999"))
    return {"user": user_id, "roles": user.roles, "cards": cards,
            "delay_reasons": [{"reason": code, "label": label} for code, label in pack(k).tables["delay_reasons"].items()]}


def acknowledge(k: Any, *, user_id: str, case_id: str, task: str, outcome: str, reason: str | None = None,
                reason_text: str = "", note: str = "", idempotency_key: str | None = None) -> dict[str, Any]:
    """Done (a reserved decision with a receipt) or can't complete (a reason from the policy, recorded here)."""
    case = _case_row(k, case_id)
    run = k.orchestrator.run(case["run_id"])
    if task not in task_steps(k):
        raise ExitError(f"unknown task {task}", 404)
    user = k.principal(user_id)
    roles = _roles_for(k, _action_of(k, run, task))
    if not set(roles) & set(user.roles):
        raise ExitError(f"only {' or '.join(ROLE_NAMES.get(r, r) for r in roles)} can update this card", 403)
    sr = k.orchestrator.steps(run["id"])[task]
    if sr["status"] == "done":
        return {"ok": True, "already_done": True, "case": case_view(k, case)}      # a retry of a "done": nothing more to do
    item = k.queue.open_for_step(run["id"], task)
    if item is None:
        raise ExitError("this card is not open yet", 409)

    if outcome == "done":
        k.decide(item["id"], user_id, "approve", context_hash=item["context_hash"], note=note,
                 values={"outcome": "done"}, channel="exit_tasks")
        return {"ok": True, "case": case_view(k, case)}
    if outcome != "cant_complete":
        raise ExitError("outcome must be done or cant_complete")

    rules = pack(k)
    decision = rules.evaluate({"delay_reason": reason, "delay_text": reason_text or ""})
    if not decision.ok:
        raise ExitError(decision.error or "pick a reason from the list")
    key = idempotency_key or f"exit:{case_id}:{task}:blocked:{reason}:{(reason_text or '').strip().lower()}:{item['id']}"
    with k.store.tx() as conn:
        inserted = conn.execute(
            "INSERT OR IGNORE INTO exit_v2_task_notes (key, case_id, task, status, reason, reason_text, by_user, at) "
            "VALUES (?,?,?,?,?,?,?,?)", (key, case_id, task, "blocked", reason, reason_text or None, user_id, k.clock.now_iso())).rowcount
    if inserted:
        k.audit.append(AuditEntry(actor=user.label, action=f"exit_v2.cant_complete.{task}", kind="human", outcome="blocked",
                                  run_id=run["id"], step_id=task, inputs={"case_id": case_id, "reason": reason, "idempotency_key": key},
                                  policy_versions=[rules.ref], rule_ids=decision.rule_ids,
                                  detail={"reason_label": decision.outputs.get("delay_reason_label"), "reason_text": reason_text or None}))
    return {"ok": True, "recorded": bool(inserted), "case": case_view(k, case)}


# ── letters: drafted by the workflow, sent by HR ────────────────────────────────

def send_letters(k: Any, *, user_id: str, case_id: str) -> dict[str, Any]:
    case = _case_row(k, case_id)
    run = k.orchestrator.run(case["run_id"])
    steps = k.orchestrator.steps(run["id"])
    letters = steps.get("draft_letters") or {}
    if letters.get("status") != "done":
        raise ExitError("the letters are drafted after Payroll signs off F&F", 409)
    user = k.principal(user_id)
    subject = k.sor.subject_view(case["person_id"])
    key = f"exit:{case['person_id']}:letters:v2"
    body = letters["outputs"]["relieving_letter"] + "\n\n---\n\n" + letters["outputs"]["experience_letter"]
    proposal = ProposedAction(action="mail.send", args={"to": subject.get("email"), "subject": "Your relieving and experience letters",
                                                       "body": body}, idem_key=key, connector="mail", connector_action="send",
                              run_id=run["id"], step_id="send_letters", subject_id=case["person_id"], workflow=WORKFLOW)
    result = k.executor.submit(proposal, user, subject)
    if not result.done:
        raise ExitError(f"not sent: {result.reason}", 502 if result.outcome in ("retrying", "waiting") else 403)
    with k.store.tx() as conn:
        conn.execute("INSERT OR IGNORE INTO exit_v2_task_notes (key, case_id, task, status, by_user, at) VALUES (?,?,?,?,?,?)",
                     (key, case_id, "letters", "sent", user_id, k.clock.now_iso()))
    return {"ok": True, "outcome": result.outcome, "case": case_view(k, case)}


# ── F&F reminders and escalations ───────────────────────────────────────────────

def sweep(k: Any) -> dict[str, int]:
    """Remind at amber, escalate at breach: one message per open task per day, whatever the number of retries.

    The idempotency key is (case, task, kind, day), so a second sweep on the same day, a retry after a mail
    outage, or two sweeps racing all produce one message. Uses the platform clock, so /api/clock/advance moves it.
    """
    adopt_exits(k)
    sent = skipped = waiting = 0
    with _sweep_lock:
        rules = pack(k)
        today = k.clock.today()
        for case in list_cases(k):
            if not case["open"] or not (case["send_reminder"] or case["escalate"]):
                continue
            kind, table = ("escalation", "breach_escalate") if case["escalate"] else ("reminder", "amber_remind")
            run = k.orchestrator.run(case["run_id"])
            wf = k.registry.workflow(run["workflow"], run["version"])
            agent = k.orchestrator.agent_for(run, wf)
            subject = k.sor.subject_view(case["person_id"])
            for task in case["tasks"]:
                if task["state"] not in ("open", "blocked"):
                    continue
                key = f"exit:{case['id']}:{task['task']}:{kind}:{today}:v2"
                if k.store.one("SELECT key FROM exit_v2_nudges WHERE key=?", (key,)):
                    skipped += 1
                    continue
                roles = list(rules.tables[table].get(task["task"]) or [])
                result = k.executor.submit(ProposedAction(
                    action="mail.send", connector="mail", connector_action="send", idem_key=key, run_id=run["id"],
                    step_id=f"fnf_{kind}", subject_id=case["person_id"], workflow=WORKFLOW,
                    args={"to": ", ".join(f"{r}@tbo-synthetic.example" for r in roles),
                          "subject": f"{'Escalation' if kind == 'escalation' else 'Reminder'}: F&F for {case['employee']} "
                                     f"(day {case['days_after_last_day']} after the last working day)",
                          "body": f"{task['team']} card still open: {task['label']}. {case['why']}. F&F is due on {case['fnf_due_on']}."},
                ), agent, subject)
                if not result.done:
                    waiting += 1          # the mail system is down: the same key is retried on the next sweep
                    continue
                with k.store.tx() as conn:
                    conn.execute("INSERT OR IGNORE INTO exit_v2_nudges (key, case_id, task, kind, day, roles, at) VALUES (?,?,?,?,?,?,?)",
                                 (key, case["id"], task["task"], kind, today, ",".join(roles), k.clock.now_iso()))
                k.audit.append(AuditEntry(actor=agent.label, action=f"exit_v2.fnf_{kind}", kind="step", outcome="ok",
                                          run_id=run["id"], step_id=task["task"], on_behalf_of=agent.on_behalf_of.label,
                                          inputs={"case_id": case["id"], "idempotency_key": key, "roles": roles},
                                          policy_versions=[rules.ref], rule_ids=case["rule_ids"],
                                          detail={"fnf_status": case["fnf_status"], "days_after_last_day": case["days_after_last_day"],
                                                  "mail_outcome": result.outcome}))
                sent += 1
    return {"sent": sent, "already_sent_today": skipped, "waiting_on_mail": waiting}


# ── timeline ────────────────────────────────────────────────────────────────────

STEP_WORDS = {"open_clearance": "Clearance cards opened for IT, Admin and HR Ops",
              "suspend_email": "Email account suspended (not deleted)",
              "prepare_settlement": "Settlement draft prepared in payroll",
              "draft_letters": "Relieving and experience letters drafted, held for HR to send",
              "mark_exited": "Marked as exited in the record",
              "start_retention": "Data retention clocks started",
              "compute_notice": "Notice period worked out by rule",
              "compute_settlement": "Final settlement worked out by rule"}


def timeline(k: Any, case: dict[str, Any]) -> list[dict[str, Any]]:
    run = k.orchestrator.run(case["run_id"])
    events: list[dict[str, Any]] = []
    for e in k.audit.for_run(run["id"]):
        action, step, actor = e["action"], e["step_id"], e["actor"]
        who = _user_name(k, actor.split(":", 1)[1]) if actor.startswith("human:") else "HR Autopilot"
        if action.startswith("run.start."):
            text = f"{who} opened the case ({case['exit_type']})"
        elif action == "queue.reserved":
            roles = (e["inputs"] or {}).get("approver_roles") or []
            what = _task_label(k, step) if step in task_steps(k) else _step_title(k, run, step)
            text = f"Waiting for {', then '.join(ROLE_NAMES.get(r, r) for r in roles)}: {what}"
        elif action.startswith("decide."):
            verb = {"approve": "approved", "reject": "rejected"}.get(e["outcome"], e["outcome"])
            text = f"{who} {verb}: {_step_title(k, run, step)}"
            if step in task_steps(k) and e["outcome"] == "approve":
                text = f"{who} marked done: {_task_label(k, step)}"
        elif action.startswith("step.complete.") and step in STEP_WORDS:
            text = STEP_WORDS[step]
        elif action.startswith("step.schedule.") and step == "open_clearance":
            text = f"Clearance cards scheduled to open on {_office_day((e['detail'] or {}).get('scheduled_for'))}"
        elif action.startswith("exit_v2.cant_complete."):
            d = e["detail"] or {}
            text = f"{who} can't complete {_team_of(k, step)}'s card: {d.get('reason_label')}" + (f" ({d['reason_text']})" if d.get("reason_text") else "")
        elif action.startswith("exit_v2.fnf_"):
            roles = (e["inputs"] or {}).get("roles") or []
            kind = "Escalated" if action.endswith("escalation") else "Reminded"
            text = f"{kind} {', '.join(ROLE_NAMES.get(r, r) for r in roles)} about {_team_of(k, step)}'s card (F&F day {(e['detail'] or {}).get('days_after_last_day')})"
        elif action == "mail.send" and step == "send_letters" and e["outcome"] == "ok":
            text = f"{who} sent the relieving and experience letters"
        else:
            continue
        events.append({"at": e["at"], "text": text, "kind": e["kind"]})
    return events


def _step_title(k: Any, run: dict[str, Any], step_id: str | None) -> str:
    if not step_id:
        return ""
    if step_id in task_steps(k):
        return f"{_team_of(k, step_id)}: {_task_label(k, step_id)}"
    return k.registry.workflow(run["workflow"], run["version"]).step(step_id).title or step_id
