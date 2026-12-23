"""Pay extras: bonuses, arrears and salary loans. Asked for here, approved by the HR Head and Finance, paid by payroll.

* What was approved is read from the recorded events; the amounts stay in this table and on the Pay page.
* An approved extra goes into the first pay run prepared from its month on, so a late approval is paid late, never lost.
* A loan is taken back by the runs after the one that paid it out, one part each, until nothing is left.
"""
from __future__ import annotations

import threading
from typing import Any

from apps.api.routes._kernel_record import acting
from apps.api.routes import _pay_review_service as pay_review
from apps.api.routes import _payroll_service as payroll
from apps.api.routes._private_words import sounds_private
from apps.api.routes._quiet_rules import evaluate_quietly
from core import org
from core.db import loads
from core.intents import record_reader

SCHEMA = """CREATE TABLE IF NOT EXISTS pay_extras (id TEXT PRIMARY KEY, idem_key TEXT NOT NULL UNIQUE, person_id TEXT NOT NULL, kind TEXT NOT NULL, month TEXT NOT NULL,
            amount REAL NOT NULL, months INTEGER, monthly REAL, reason TEXT NOT NULL, asked_by TEXT NOT NULL, run_id TEXT, at TEXT NOT NULL)"""
_lock = threading.Lock()


def _pack(k: Any) -> Any:
    return k.registry.pack("pay_extras", k.clock.today())


def _rows(k: Any) -> list[dict[str, Any]]:
    with k.store.tx() as conn:
        conn.execute(SCHEMA)
    approved = {loads(e["payload"], {}).get("request_id") for e in k.store.query("SELECT payload FROM lifecycle_events WHERE event='pay.extra_approved'")}
    out = []
    for r in k.store.query("SELECT * FROM pay_extras WHERE run_id IS NOT NULL ORDER BY at DESC, rowid DESC"):
        refused = (k.orchestrator.steps(r["run_id"]).get("approve") or {}).get("status") == "rejected"
        out.append({**r, "state": "approved" if r["id"] in approved else "turned_down" if refused else "waiting"})
    return out


def _history(k: Any) -> list[tuple[str, dict[str, dict[str, Any]]]]:
    """Every pay run that counts, oldest first, as (month, lines by person)."""
    return sorted((r["month"], {line["person_id"]: line for line in r["lines"]}) for r in payroll.runs(k) if r["state"] != "turned_down")


def _loan(row: dict[str, Any], history: list[tuple[str, dict[str, dict[str, Any]]]], before: str) -> tuple[str | None, float]:
    """The month a loan was paid out, and what is still owed before a given month."""
    paid_out = next((m for m, lines in history if row["id"] in lines.get(row["person_id"], {}).get("extra_ids", [])), None)
    back = sum(lines.get(row["person_id"], {}).get("loan_due", 0) for m, lines in history if paid_out and paid_out < m < before)
    return paid_out, max(row["amount"] - back, 0) if paid_out else row["amount"]


def _instalments(row: dict[str, Any], history: list[tuple[str, dict[str, dict[str, Any]]]], left: float) -> list[dict[str, Any]]:
    """What has been taken back so far, then what is planned: the monthly amount until nothing is left."""
    paid_out = _loan(row, history, "9999-12")[0]
    if not paid_out:
        return []
    taken = [(m, lines.get(row["person_id"], {}).get("loan_due", 0)) for m, lines in history if m > paid_out]
    out = [{"month": m, "amount": amount, "taken": True} for m, amount in taken if amount]
    month = max([paid_out, *(m for m, _ in taken)])
    while left > 0:
        year, number = int(month[:4]), int(month[5:7])
        month = f"{year + number // 12}-{number % 12 + 1:02d}"
        out.append({"month": month, "amount": min(row["monthly"], left), "taken": False})
        left -= out[-1]["amount"]
    return out


def _at_exit(k: Any) -> dict[str, float]:
    """What each person's final settlement has already taken back. It must not be taken again from a salary."""
    back = {}
    for r in k.store.query("SELECT id, subject FROM workflow_runs WHERE workflow='exit' AND version>=4 AND status NOT IN ('rejected','cancelled','failed','compensated')"):
        step = k.orchestrator.steps(r["id"]).get("compute_settlement") or {}
        if step.get("status") == "done":
            back[r["subject"]] = back.get(r["subject"], 0) + (step["outputs"].get("loan_recovered") or 0)
    return back


def has_loan(k: Any, person_id: str) -> bool:
    """A loan that is asked for, approved or being paid back."""
    history = _history(k)
    return any(r["kind"] == "loan" and r["person_id"] == person_id and r["state"] != "turned_down" and _loan(r, history, "9999-12")[1] > 0 for r in _rows(k))


@record_reader("exit.facts")
def _exit_facts(k: Any, profile: dict[str, Any], text: str) -> dict[str, Any]:
    """A resignation sent in chat carries the open loan, so Finance is asked to confirm it before final pay."""
    return {"has_loan": has_loan(k, profile["person_id"])}


def owed(k: Any, person_id: str) -> float:
    """What a person has been paid as a loan and has not paid back yet."""
    history, left = _history(k), 0.0
    for r in _rows(k):
        if r["kind"] == "loan" and r["person_id"] == person_id and r["state"] == "approved":
            paid_out, still = _loan(r, history, "9999-12")
            left += still if paid_out else 0
    return left


def confirming_loan(k: Any, item: dict[str, Any]) -> float | None:
    """For Finance's "confirm the loan" task, the figure it confirms. It always comes from the pay runs, never from the browser."""
    if (item.get("packet") or {}).get("task") != "confirm_loan" or not item.get("run_id"):
        return None
    return owed(k, k.orchestrator.run(item["run_id"])["subject"])


def due(k: Any, month: str) -> dict[str, dict[str, Any]]:
    """What payroll adds to, or takes from, each person's pay in a month."""
    history, out, at_exit = _history(k), {}, _at_exit(k)
    for row in _rows(k):
        if row["state"] != "approved":
            continue
        mine = out.setdefault(row["person_id"], {"bonus": 0, "arrears": 0, "loan_paid_out": 0, "loan_due": 0, "extra_ids": []})
        paid = next((m for m, lines in history if row["id"] in lines.get(row["person_id"], {}).get("extra_ids", [])), None)
        if paid is None and row["month"] <= month:
            mine["loan_paid_out" if row["kind"] == "loan" else row["kind"]] += row["amount"]
            mine["extra_ids"].append(row["id"])
        elif row["kind"] == "loan" and paid and paid < month:
            mine["loan_due"] += min(row["monthly"], max(_loan(row, history, month)[1] - at_exit.get(row["person_id"], 0), 0))
    return out


def page(k: Any, user: dict[str, Any]) -> dict[str, Any]:
    tables, me, roles, rows = _pack(k).tables, org.person_for_user(k, user), set(user["roles"]), _rows(k)
    history, at_exit = _history(k), _at_exit(k)
    view = lambda r: {**{f: r[f] for f in ("id", "kind", "month", "amount", "months", "monthly", "reason", "state", "at")}, "label": tables["kinds"][r["kind"]],  # noqa: E731
                      "name": k.sor.person(r["person_id"])["display_name"], "left": max(_loan(r, history, "9999-12")[1] - at_exit.get(r["person_id"], 0), 0) if r["kind"] == "loan" and r["state"] == "approved" else None}
    def mine(r: dict[str, Any]) -> dict[str, Any]:
        shown = view(r)
        return {**shown, "instalments": _instalments(r, history, shown["left"]) if shown["left"] is not None else []}
    can_ask = bool(roles & set(tables["askers"]["roles"]))
    sees_all = can_ask or bool(roles & {"hr_head", "finance_controller"})
    return {"policy": _pack(k).ref, "kinds": tables["kinds"], "can_ask": can_ask, "mine": [mine(r) for r in rows if r["person_id"] == me], "month": k.clock.today()[:7],
            "all": [view(r) for r in rows if r["person_id"] != me] if sees_all else [],
            "people": sorted(({"id": p["id"], "name": p["display_name"]} for p in k.sor.people("employee") if p["id"] != me and p["attrs"].get("status") == "active"), key=lambda p: p["name"]) if can_ask else []}


def _leaving(k: Any, person_id: str) -> bool:
    return bool(k.store.query("SELECT 1 FROM workflow_runs WHERE workflow='exit' AND subject=? AND status IN ('running','waiting','paused')", (person_id,)))


def ask(k: Any, user: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    me, kind, key, reason = org.person_for_user(k, user), str(body.get("kind") or ""), str(body.get("idempotency_key") or ""), str(body.get("reason") or "").strip()[:300]
    person_id, month = str(body.get("person_id") or me or ""), str(body.get("month") or k.clock.today()[:7])
    payroll._month(month)
    person = k.sor.person(person_id)
    if not key or not me or not person or person["kind"] != "employee" or person["attrs"].get("status") != "active":
        raise payroll.PayrollError("Choose a person and try again.", 422)
    try:
        amount, months = round(float(body.get("amount") or 0)), int(body.get("months") or 0) or None
    except (TypeError, ValueError):
        raise payroll.PayrollError("Give the amount as a number.", 422) from None
    with _lock:
        rows = _rows(k)
        row = k.store.one("SELECT * FROM pay_extras WHERE idem_key=?", (f"{user['id']}:{key}",))
        if row and row["run_id"]:
            return page(k, user)
        history = _history(k)
        theirs = [r for r in rows if r["person_id"] == person_id and r["kind"] == kind and r["state"] != "turned_down"]
        facts = pay_review._facts(k, person_id)
        ruled = evaluate_quietly(k, "pay_extras", {
            "kind": kind, "for_self": person_id == me, "can_ask": bool(set(user["roles"]) & set(_pack(k).tables["askers"]["roles"])), "amount": amount, "basic": facts["basic"], "months": months,
            "months_here": facts["months_here"], "open_loan": kind == "loan" and any(_loan(r, history, "9999-12")[1] > 0 for r in theirs), "leaving": _leaving(k, person_id), "already_asked": kind != "loan" and any(r["month"] == month for r in theirs),
            "month_closed": month < k.clock.today()[:7] or any(m == month for m, _ in history), "reason_length": len(reason), "private_words": sounds_private(k, reason)}, user, ("kind",))
        if not ruled.ok:
            raise payroll.PayrollError(f"{ruled.error[0].upper()}{ruled.error[1:]} (rule {ruled.error_rule}).", 422)
        extra_id = row["id"] if row else f"EXT-{k.store.one('SELECT COUNT(*) AS n FROM pay_extras')['n'] + 1001}"
        with k.store.tx() as conn:
            conn.execute("INSERT OR IGNORE INTO pay_extras VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", (extra_id, f"{user['id']}:{key}", person_id, kind, month, amount, months if kind == "loan" else None,
                                                                                               ruled.outputs.get("monthly"), reason, user["name"], None, k.clock.now_iso()))
        # A row without a run was never sent: the same key picks it up again here.
        run_id = k.orchestrator.start("pay_extra", subject_id=person_id, principal=acting(k, user, person_id), inputs={"request_id": extra_id, "kind": kind, "label": _pack(k).tables["kinds"][kind].lower()})
        with k.store.tx() as conn:
            conn.execute("UPDATE pay_extras SET run_id=? WHERE id=?", (run_id, extra_id))
    return page(k, user)
