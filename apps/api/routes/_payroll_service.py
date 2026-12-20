"""Payroll: prepare a month, have Finance sign it off, then show each person their own payslip.

* Every figure comes from policies/payroll; this file gathers the facts (salary, unpaid days, approved expenses).
* A prepared run is frozen with a fingerprint. What Finance signs is what the payslips show.
* HR prepares and Finance signs (payroll.sign_off, reserved). No bank is connected; no money moves.
* A person sees only their own payslips. The whole run is for the roles in the pack's `view_roles`.
"""
from __future__ import annotations

import hashlib
import threading
from datetime import date, timedelta
from typing import Any

from apps.api.routes._kernel_record import acting
from apps.api.routes import _attendance_service as attendance
from apps.api.routes import _expense_service as expenses
from apps.api.routes._work_calendar import holidays_off
from apps.api.routes._quiet_rules import evaluate_quietly
from core import org
from core.db import dumps, loads
from core.types import Principal, ProposedAction

WORKFLOW = "payroll_run"
SCHEMA = """CREATE TABLE IF NOT EXISTS payroll_runs (id TEXT PRIMARY KEY, month TEXT NOT NULL, lines TEXT NOT NULL, blocked TEXT NOT NULL,
    total REAL NOT NULL, fingerprint TEXT NOT NULL, run_id TEXT, prepared_by TEXT NOT NULL, created_at TEXT NOT NULL)"""
CHOICES = "CREATE TABLE IF NOT EXISTS tax_choices (id TEXT PRIMARY KEY, person_id TEXT NOT NULL, said TEXT NOT NULL)"
DECLARED = ("savings", "health", "rent")
FIGURES = ("gross", "house_rent", "allowance", "unpaid", "pf", "professional_tax", "income_tax", "net", "look_again")
EXTRAS = ("bonus", "arrears", "loan_paid_out", "loan_due")
_lock = threading.Lock()


class PayrollError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _pack(k: Any) -> Any:
    return k.registry.pack("payroll", k.clock.today())


def _may(k: Any, user: dict[str, Any], which: str) -> bool:
    return bool(set(user["roles"]) & set(_pack(k).tables[which]["roles"]))


def _ready(k: Any) -> None:
    with k.store.tx() as conn:
        conn.execute(SCHEMA)


# ── facts about one person ────────────────────────────────────────────────────

def basic_on(k: Any, person_id: str, day: str) -> float | None:
    """The monthly basic in force on a day: the record's figure, or the latest approved pay change that had begun."""
    basic = k.sor.person(person_id)["attrs"].get("basic_monthly")
    for row in k.store.query("SELECT person_id AS review_id, payload FROM lifecycle_events WHERE event='pay.review_approved' ORDER BY seq"):
        if loads(row["payload"], {})["from"] <= day:
            lines = loads(k.store.one("SELECT lines FROM pay_reviews WHERE id=?", (row["review_id"],))["lines"], [])
            basic = next((line["new_basic"] for line in lines if line["person_id"] == person_id), basic)
    return basic


def package(k: Any, person_id: str) -> list[dict[str, Any]]:
    """Each time this person's pay changed, newest first, with its parts as today's rules split them."""
    attrs, rules, today = k.sor.person(person_id)["attrs"], _pack(k), k.clock.today()
    joined = str(attrs.get("date_of_joining") or attrs.get("start_date") or today)
    starts = {loads(r["payload"], {})["from"] for r in k.store.query("SELECT payload FROM lifecycle_events WHERE event='pay.review_approved'")}
    rows, last = [], None
    for day in [joined, *sorted(s for s in starts if s > joined)]:
        basic = basic_on(k, person_id, day)
        if basic and basic != last:
            rows.append({"from": day, **{f: rules.evaluate({**_tax_facts(k, person_id, day), "basic": basic}).outputs[f] for f in ("house_rent", "allowance", "gross")}, "basic": basic})
            last = basic
    now = max((r["from"] for r in rows if r["from"] <= today), default=None)
    return [{**r, "state": "now" if r["from"] == now else "later" if r["from"] > today else "before"} for r in reversed(rows)]


def declaration(k: Any, person_id: str) -> dict[str, Any]:
    """The latest tax choice. The recorded event only points to it, because events are copied into the history log."""
    with k.store.tx() as conn:
        conn.execute(CHOICES)
    event = k.store.one("SELECT payload FROM lifecycle_events WHERE person_id=? AND event='payroll.declared' ORDER BY seq DESC LIMIT 1", (person_id,))
    row = k.store.one("SELECT said FROM tax_choices WHERE id=?", (loads(event["payload"], {}).get("choice"),)) if event else None
    return {"regime": "new", **{f: 0 for f in DECLARED}, **(loads(row["said"], {}) if row else {})}


def _tax_facts(k: Any, person_id: str, day: str) -> dict[str, Any]:
    state = org.state_of(k, person_id)
    law = k.registry.pack("state_rules", k.clock.today()).evaluate({"state": state}).outputs
    from apps.api.routes import _tax_proofs_service as proofs     # it reads declarations from this module
    said = proofs.counted(k, person_id, declaration(k, person_id), day)
    return {"basic": basic_on(k, person_id, day), "state": state or "default", "state_on_record": bool(state), "jurisdiction": law["jurisdiction"], "pf_applies": law["pf_applies"],
            "regime": said["regime"], **{f: said[f] for f in DECLARED}}


def _unpaid_days(k: Any, person_id: str, first: date, last: date) -> float:
    """From attendance, by its own rules. A person with no attendance on record has none counted against them."""
    recorded, leave = attendance._recorded(k, person_id)
    if not recorded:
        return 0.0
    rules, off = attendance.pack(k), holidays_off(k, person_id)
    day, total = max(first, date.fromisoformat(min(recorded))), 0.0
    while day <= last:
        iso = day.isoformat()
        total += attendance._day_view(k, rules, attendance.shift_of(k, person_id, iso), off, recorded.get(iso, {}), iso, leave)["unpaid_days"]
        day += timedelta(days=1)
    return total


def _month(month: str) -> tuple[date, date]:
    try:
        first = date.fromisoformat(f"{month}-01")
    except ValueError:
        raise PayrollError("Choose a month.", 422) from None
    return first, (first.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)


# ── preparing a month ─────────────────────────────────────────────────────────

def work_out(k: Any, month: str) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """Every person's line, and everybody whose pay could not be worked out with the reason."""
    first, last = _month(month)
    until = min(last, date.fromisoformat(k.clock.today()) - timedelta(days=1))
    rules, before = _pack(k), _last_net(k, month)
    owed: dict[str, list[tuple[str, float]]] = {}
    for c in expenses.claims(k):
        if c["state"] == "approved":
            owed.setdefault(c["person_id"], []).append((c["id"], c["amount"] - c["advance"]))
    advances = expenses._paid(k, "expense.paid")
    for t in expenses.trips(k):
        if t["state"] == "approved" and t["advance"] and t["id"] not in advances:
            owed.setdefault(t["person_id"], []).append((t["id"], t["advance"]))
    from apps.api.routes import _pay_extras_service as extras      # it reads pay runs from this module
    one_off = extras.due(k, month)
    lines, blocked = [], []
    for person in k.sor.people(kind="employee"):
        pid, attrs = person["id"], person["attrs"]
        joined = date.fromisoformat(attrs.get("date_of_joining") or attrs.get("start_date") or "2000-01-01")
        if attrs.get("status") != "active" or joined > last:
            continue
        extra = owed.get(pid, [])
        facts = {**_tax_facts(k, pid, last.isoformat()), "unpaid_days": _unpaid_days(k, pid, first, until),
                 "days_before_joining": max((joined - first).days, 0), "last_net": before.get(pid),
                 "expenses": sum(max(v, 0) for _, v in extra), "recover": sum(max(-v, 0) for _, v in extra)}
        added = one_off.get(pid, {})
        facts |= {f: added.get(f, 0) for f in EXTRAS}
        ruled = rules.evaluate(facts)
        if not ruled.ok:
            blocked.append({"person_id": pid, "name": person["display_name"], "why": f"{ruled.error} (rule {ruled.error_rule})"})
            continue
        lines.append({"person_id": pid, "name": person["display_name"], **{f: facts[f] for f in ("basic", "unpaid_days", "days_before_joining", "expenses", "recover", "regime", *EXTRAS)},
                      **{f: ruled.outputs[f] for f in FIGURES}, "expense_ids": [i for i, _ in extra], "extra_ids": added.get("extra_ids", []), "policy": ruled.pack_ref})
    return lines, blocked


def _last_net(k: Any, month: str) -> dict[str, float]:
    """Take-home pay in the last signed month, without expenses, so a refund never looks like a raise."""
    signed = [r for r in runs(k) if r["state"] == "signed" and r["month"] < month]
    return {line["person_id"]: line["net"] - line["expenses"] + line["recover"] - sum(line.get(f, 0) for f in ("bonus", "arrears", "loan_paid_out")) for line in signed[0]["lines"]} if signed else {}


def runs(k: Any) -> list[dict[str, Any]]:
    _ready(k)
    out = []
    for r in k.store.query("SELECT * FROM payroll_runs ORDER BY month DESC, created_at DESC, id DESC"):
        steps = k.orchestrator.steps(r["run_id"]) if r["run_id"] else {}
        status = {s: (steps.get(s) or {}).get("status") for s in ("sign_off", "record_run")}
        state = "signed" if status["record_run"] == "done" else "turned_down" if status["sign_off"] == "rejected" else "waiting"
        out.append({**r, "lines": loads(r["lines"], []), "blocked": loads(r["blocked"], []), "state": state})
    return out


def prepare(k: Any, user: dict[str, Any], month: str) -> dict[str, Any]:
    """Freeze the month and send it to Finance. A month already waiting or signed is never prepared twice."""
    if not _may(k, user, "prepare_roles"):
        raise PayrollError("HR operations prepares the pay run.", 403)
    if _month(month)[0] > date.fromisoformat(k.clock.today()):
        raise PayrollError("That month has not begun.", 422)
    with _lock:
        earlier = [r for r in runs(k) if r["month"] == month]
        if not any(r["state"] in ("waiting", "signed") for r in earlier):
            lines, blocked = work_out(k, month)
            ruled = k.pdp.evaluate("payroll", {"people": len(lines), "blocked": len(blocked)}, actor=f"human:{user['id']}")
            if not ruled.ok:
                raise PayrollError(f"{ruled.error[0].upper()}{ruled.error[1:]} (rule {ruled.error_rule}).", 409)
            pay_id, fingerprint = f"PAY-{month}-{len(earlier) + 1}", _fingerprint(lines)
            total = float(sum(line["net"] for line in lines))
            with k.store.tx() as conn:
                conn.execute("INSERT INTO payroll_runs VALUES (?,?,?,?,?,?,?,?,?)",
                             (pay_id, month, dumps(lines), dumps(blocked), total, fingerprint, None, user["id"], k.clock.now_iso()))
            run_id = k.orchestrator.start(WORKFLOW, subject_id=None, principal=k.principal(user["id"]), inputs={
                "pay_run_id": pay_id, "month": month, "people": len(lines), "blocked": 0, "total": total, "fingerprint": fingerprint,
                "flagged": sum(bool(line["look_again"]) for line in lines), "expense_ids": [i for line in lines for i in line["expense_ids"]]})
            with k.store.tx() as conn:
                conn.execute("UPDATE payroll_runs SET run_id=? WHERE id=?", (run_id, pay_id))
    return office(k, user, month)


def _fingerprint(lines: list[dict[str, Any]]) -> str:
    return hashlib.sha256(dumps(lines).encode()).hexdigest()[:12]


# Requests that change somebody's pay once they are approved.
CHANGES_PAY = {"leave": "Leave", "leave_encashment": "Leave paid out", "attendance_request": "Attendance corrections", "expense_claim": "Expense claims",
               "travel_request": "Trips", "pay_extra": "Bonuses, arrears and loans", "tax_proof": "Tax proofs"}


def checks(k: Any, month: str, lines: list[dict[str, Any]]) -> dict[str, Any]:
    """What to look at before a month goes to Finance: who is in it, what is still undecided, and what changes pay."""
    first, last = _month(month)
    paid = {line["person_id"] for line in lines}
    joined = [p["display_name"] for p in k.sor.people(kind="employee") if p["id"] in paid and first.isoformat() <= str(p["attrs"].get("date_of_joining") or "") <= last.isoformat()]
    waiting = dict.fromkeys(CHANGES_PAY, 0)
    for item in k.queue.list("open"):
        workflow = k.orchestrator.run(item["run_id"])["workflow"] if item.get("run_id") else None
        if workflow in waiting:
            waiting[workflow] += 1
    changes = [("Unpaid days", "unpaid"), ("Expenses paid back", "expenses"), ("Bonuses", "bonus"), ("Arrears", "arrears"), ("Loans paid out", "loan_paid_out"), ("Loans paid back", "loan_due"), ("Advances taken back", "recover")]
    return {"people": len(lines), "joined": joined, "waiting": [{"label": CHANGES_PAY[w], "count": n} for w, n in waiting.items() if n],
            "changes": [{"label": label, "people": sum(1 for line in lines if line.get(f)), "amount": sum(line.get(f) or 0 for line in lines)} for label, f in changes],
            "look_again": sum(bool(line["look_again"]) for line in lines)}


def against_last(lines: list[dict[str, Any]], month: str, every: list[dict[str, Any]]) -> dict[str, Any] | None:
    """This month beside the last signed one: the totals, and who is in one and not the other."""
    last = next((r for r in every if r["state"] == "signed" and r["month"] < month), None)
    if not last:
        return None
    now, then = {line["person_id"]: line["name"] for line in lines}, {line["person_id"]: line["name"] for line in last["lines"]}
    parts = [("Pay", "gross"), ("Unpaid days", "unpaid"), ("Provident Fund", "pf"), ("Income tax", "income_tax"), ("Expenses", "expenses"), ("To pay out", "net")]
    total = lambda rows, f: sum(row.get(f) or 0 for row in rows)  # noqa: E731
    return {"month": last["month"], "people": [len(then), len(now)], "rows": [{"label": label, "then": total(last["lines"], f), "now": total(lines, f)} for label, f in parts],
            "added": sorted(now[p] for p in now.keys() - then.keys()), "gone": sorted(then[p] for p in then.keys() - now.keys())}


def office(k: Any, user: dict[str, Any], month: str | None = None) -> dict[str, Any]:
    """The payroll desk: this month as it stands, or the frozen run once there is one."""
    if not _may(k, user, "view_roles"):
        raise PayrollError("Only HR operations, the HR Head and Finance see the pay run.", 403)
    month = month or k.clock.today()[:7]
    every = runs(k)
    run = next((r for r in every if r["month"] == month and r["state"] != "turned_down"), None)
    lines, blocked = (run["lines"], run["blocked"]) if run else work_out(k, month)
    parts = ("gross", "unpaid", "pf", "professional_tax", "income_tax", "expenses", "net")
    return {"month": month, "state": run["state"] if run else "draft", "pay_run_id": run and run["id"], "fingerprint": run and run["fingerprint"],
            "unchanged": run is None or _fingerprint(run["lines"]) == run["fingerprint"],
            "lines": sorted(lines, key=lambda line: (not line["look_again"], -line["unpaid_days"], line["name"])), "blocked": blocked,
            "totals": {p: sum(line[p] for line in lines) for p in parts}, "may_prepare": _may(k, user, "prepare_roles"), "policy": _pack(k).ref,
            "against": against_last(lines, month, every), "checks": None if run else checks(k, month, lines),
            "history": [{f: r[f] for f in ("id", "month", "state", "total")} for r in every]}


# ── one's own pay ─────────────────────────────────────────────────────────────

def mine(k: Any, user: dict[str, Any]) -> dict[str, Any]:
    person_id = org.person_for_user(k, user)
    if not person_id:
        raise PayrollError("Your sign-in has no employee record, so there is no pay to show.", 404)
    slips = [{"id": r["id"], "month": r["month"], **line} for r in runs(k) if r["state"] == "signed" for line in r["lines"] if line["person_id"] == person_id]
    rules, facts, said = _pack(k), _tax_facts(k, person_id, k.clock.today()), declaration(k, person_id)
    compare = {}
    for regime in rules.tables["regimes"]:
        ruled = rules.evaluate({**facts, "regime": regime})
        compare[regime] = {f: ruled.outputs.get(f) for f in ("taxable", "tax_year", "income_tax", "deductions")} if ruled.ok else None
        if ruled.ok:
            compare[regime] |= {"year_pay": ruled.outputs["gross"] * 12, "standard": rules.tables["standard_deduction"][regime], "no_tax_up_to": rules.tables["no_tax_up_to"][regime], "cess": rules.tables["cess"]["default"]}
    now = rules.evaluate(facts)
    return {"person": k.sor.person(person_id)["display_name"], "slips": slips, "package": package(k, person_id), "declared": said, "compare": compare,
            "pay": {"basic": facts["basic"], **{f: now.outputs.get(f) for f in ("house_rent", "allowance", "gross")}} if now.ok else None,
            "regimes": rules.tables["regimes"], "caps": rules.tables["deduction_cap"], "taxed": facts["jurisdiction"] == "India", "policy": rules.ref,
            "sees_run": _may(k, user, "view_roles")}


def declare(k: Any, user: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    person_id = org.person_for_user(k, user)
    if not person_id:
        raise PayrollError("Your sign-in has no employee record.", 404)
    try:
        said = {"regime": str(body.get("regime") or "new"), **{f: round(expenses._number(body.get(f), "The amount")) for f in DECLARED}}
    except expenses.ExpenseError as exc:
        raise PayrollError(str(exc), 422) from None
    if said["regime"] not in _pack(k).tables["regimes"]:
        raise PayrollError("Choose the new or the old tax rules (rule PR-G3).", 422)
    ruled = evaluate_quietly(k, "payroll", {**_tax_facts(k, person_id, k.clock.today()), **said}, user, ("regime",))
    if not ruled.ok:
        raise PayrollError(f"{ruled.error[0].upper()}{ruled.error[1:]} (rule {ruled.error_rule}).", 422)
    if said != {f: declaration(k, person_id)[f] for f in said}:
        seq = k.store.one("SELECT COUNT(*) AS n FROM lifecycle_events WHERE person_id=? AND event='payroll.declared'", (person_id,))["n"]
        key = f"payroll:declared:{person_id}:{seq + 1}"
        with k.store.tx() as conn:
            conn.execute("INSERT OR REPLACE INTO tax_choices VALUES (?,?,?)", (key, person_id, dumps(said)))
        done = k.executor.submit(ProposedAction(action="hr.self.record_event", connector="hr.self", connector_action="record_event", subject_id=person_id,
                                                idem_key=key, workflow="payroll",
                                                args={"person_id": person_id, "event": "payroll.declared", "payload": {"choice": key}}),
                                 acting(k, user, person_id), k.sor.subject_view(person_id))
        if not done.done:
            raise PayrollError(f"Not recorded: {done.reason}", done.status)
    return mine(k, user)


def ask_ai_to_sign(k: Any, user: dict[str, Any], month: str) -> dict[str, Any]:
    if not _may(k, user, "view_roles"):
        raise PayrollError("Only HR operations, the HR Head and Finance see the pay run.", 403)
    agent = Principal(id="agent:payroll_run@v1", kind="agent", name="payroll agent", on_behalf_of=k.principal(user["id"]))
    result = k.executor.submit(ProposedAction(action="payroll.sign_off", args={"month": month}, workflow=WORKFLOW, idem_key=f"ai-sign:{month}"), agent, None)
    return {"refused": result.outcome == "refused", "reason": result.reason}
