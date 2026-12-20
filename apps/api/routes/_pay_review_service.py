"""Pay review: a manager proposes raises for their own reports; the HR Head and Finance approve; payroll picks them up.

* Guideline, limits, eligibility and budget: policies/pay_review. Ratings are the published ones, never a draft.
* Nobody sees or sets their own raise. A person learns their new pay from their payslip once it starts.
* Each person's pay stays in this table: the workflow and the history log carry totals only.
* No model is called anywhere in this file.
"""
from __future__ import annotations

import threading
from datetime import date
from typing import Any

from apps.api.routes._money import rupees
from apps.api.routes._kernel_record import record_own
from apps.api.routes import _payroll_service as payroll
from apps.api.routes._quiet_rules import evaluate_quietly
from core import org
from core.db import dumps, loads
from core.types import Principal, ProposedAction

WORKFLOW = "pay_review"
SCHEMA = """CREATE TABLE IF NOT EXISTS pay_reviews (id TEXT PRIMARY KEY, cycle TEXT NOT NULL, manager_id TEXT NOT NULL, lines TEXT NOT NULL,
    total_pay REAL NOT NULL, total_raise REAL NOT NULL, run_id TEXT, created_at TEXT NOT NULL)"""
_lock = threading.Lock()

MOVES = """CREATE TABLE IF NOT EXISTS pay_budget_moves (idem_key TEXT PRIMARY KEY, cycle TEXT NOT NULL, from_id TEXT NOT NULL, to_id TEXT NOT NULL, amount REAL NOT NULL, moved_by TEXT NOT NULL, at TEXT NOT NULL)"""


class ReviewError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _pack(k: Any) -> Any:
    return k.registry.pack("pay_review", k.clock.today())


def _facts(k: Any, person_id: str) -> dict[str, Any]:
    attrs = k.sor.person(person_id)["attrs"]
    joined, today = str(attrs.get("date_of_joining") or k.clock.today()), k.clock.today()
    months = (int(today[:4]) - int(joined[:4])) * 12 + int(today[5:7]) - int(joined[5:7]) - (joined[8:10] > today[8:10])
    return {"basic": payroll.basic_on(k, person_id, today), "grade": attrs.get("grade") or "default", "rating": _rating(k, person_id), "months_here": max(months, 0)}


def _rating(k: Any, person_id: str) -> str:
    """The latest rating that was published to the person, or `none`."""
    row = k.store.one("SELECT r.facts FROM workflow_runs r JOIN step_runs s ON s.run_id=r.id AND s.step_id='publish' AND s.status='done' "
                      "WHERE r.workflow='performance_review' AND r.subject=? ORDER BY r.created_at DESC LIMIT 1", (person_id,))
    value = loads(row["facts"], {}).get("final_rating") if row else None
    return str(int(value)) if value else "none"


def reviews(k: Any) -> list[dict[str, Any]]:
    with k.store.tx() as conn:
        conn.execute(SCHEMA)
    out = []
    for r in k.store.query("SELECT * FROM pay_reviews ORDER BY created_at DESC, id DESC"):
        steps = k.orchestrator.steps(r["run_id"]) if r["run_id"] else {}
        state = {"done": "approved", "rejected": "turned_down"}.get((steps.get("approve") or {}).get("status"), "waiting")
        out.append({**r, "lines": loads(r["lines"], []), "state": state, "manager": k.sor.person(r["manager_id"])["display_name"]})
    return out


def _moved(k: Any, cycle_id: str, manager_id: str | None) -> float:
    """Budget moved to this manager in this cycle, less what was moved away."""
    with k.store.tx() as conn:
        conn.execute(MOVES)
    return sum((m["amount"] if m["to_id"] == manager_id else 0) - (m["amount"] if m["from_id"] == manager_id else 0) for m in k.store.query("SELECT * FROM pay_budget_moves WHERE cycle=?", (cycle_id,)))


def _eligible_pay(k: Any, rules: Any, manager_id: str) -> float:
    facts = [_facts(k, p) for p in org.reports_of(k, manager_id)]
    return sum(f["basic"] for f in facts if f["basic"] and (ruled := rules.evaluate(f)).ok and ruled.outputs["eligible"])


def budgets(k: Any) -> list[dict[str, Any]]:
    """Every manager's budget, what their review uses, and what is left."""
    rules, every = _pack(k), reviews(k)
    cycle, out = rules.tables["cycle"]["id"], []
    for person in k.sor.people("employee"):
        pay = _eligible_pay(k, rules, person["id"]) if person["attrs"].get("status") == "active" else 0
        if not pay:
            continue
        moved = _moved(k, cycle, person["id"])
        used = sum(r["total_raise"] for r in every if r["manager_id"] == person["id"] and r["cycle"] == cycle and r["state"] != "turned_down")
        ruled = rules.evaluate({"total_pay": pay, "total_raise": used, "moved": moved})
        out.append({"manager_id": person["id"], "manager": person["display_name"], "budget": ruled.outputs["budget"], "used": used, "left": ruled.outputs["left"], "moved": moved})
    return sorted(out, key=lambda b: b["manager"])


def move_budget(k: Any, user: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    """Take unspent budget from one manager and give it to another. The same click twice moves it once."""
    key = str(body.get("idempotency_key") or "")
    try:
        amount = round(float(body.get("amount") or 0))
    except (TypeError, ValueError):
        raise ReviewError("Give the amount as a number.", 422) from None
    with _lock:
        rules = _pack(k)
        cycle, rows = rules.tables["cycle"]["id"], {b["manager_id"]: b for b in budgets(k)}
        if key and k.store.one("SELECT 1 FROM pay_budget_moves WHERE idem_key=?", (key,)):
            return page(k, user)
        giver, taker = rows.get(body.get("from_id")), rows.get(body.get("to_id"))
        can_move = bool(set(user["roles"]) & set(rules.tables["budget_movers"]["roles"]))
        if can_move and (not key or not giver or not taker):
            raise ReviewError("Choose who gives and who gets the budget.", 422)
        ruled = k.pdp.evaluate("pay_review", {"move": amount, "unspent": giver["left"] if giver else 0, "can_move": can_move, "same_manager": giver is taker and giver is not None}, actor=f"human:{user['id']}")
        if not ruled.ok:
            raise ReviewError(f"{ruled.error[0].upper()}{ruled.error[1:]} (rule {ruled.error_rule}).", 422 if can_move else 403)
        record_own(k, user, "pay.budget_moved", {"from": giver["manager_id"], "to": taker["manager_id"], "cycle": cycle}, f"pay-budget:{key}")
        with k.store.tx() as conn:
            conn.execute("INSERT INTO pay_budget_moves VALUES (?,?,?,?,?,?,?)", (key, cycle, giver["manager_id"], taker["manager_id"], amount, user["id"], k.clock.now_iso()))
    return page(k, user)


def page(k: Any, user: dict[str, Any]) -> dict[str, Any]:
    person_id, rules = org.person_for_user(k, user), _pack(k)
    cycle, every = rules.tables["cycle"], reviews(k)
    mine = next((r for r in every if r["manager_id"] == person_id and r["cycle"] == cycle["id"] and r["state"] != "turned_down"), None)
    team = []
    for report in (org.reports_of(k, person_id) if person_id else []):
        facts = _facts(k, report)
        ruled = rules.evaluate(facts) if facts["basic"] else None
        if ruled and ruled.ok:
            team.append({"person_id": report, "name": k.sor.person(report)["display_name"], **facts, **{f: ruled.outputs[f] for f in ("eligible", "place", "low", "high")}})
    total = sum(t["basic"] for t in team if t["eligible"])
    sees_all = bool(set(user["roles"]) & set(rules.tables["see_all"]["roles"]))
    return {"cycle": cycle, "policy": rules.ref, "team": team, "total_pay": total, "moved": (moved := _moved(k, cycle["id"], person_id)), "budget": rules.evaluate({"total_pay": total, "moved": moved}).outputs["budget"],
            "budgets": budgets(k) if sees_all else None, "can_move": bool(set(user["roles"]) & set(rules.tables["budget_movers"]["roles"])),
            "review": mine, "everyone": [r for r in every if r["manager_id"] != person_id] if sees_all else None}


def send(k: Any, user: dict[str, Any], raises: list[dict[str, Any]]) -> dict[str, Any]:
    """Check every raise and the budget, then send. A manager has one live review in a cycle."""
    person_id = org.person_for_user(k, user)
    with _lock:
        now = page(k, user)
        if now["review"]:
            return now
        team = {t["person_id"]: t for t in now["team"]}
        if not raises or any(not isinstance(r, dict) or r.get("person_id") not in team for r in raises) or len({r["person_id"] for r in raises}) != len(raises):
            raise ReviewError("You can propose raises for the people who report to you, once each.", 403)
        lines = []
        for r in raises:
            try:
                pct = round(float(r.get("raise_pct") or 0), 2)
            except (TypeError, ValueError):
                raise ReviewError("A raise is a number of percent.", 422) from None
            reason = str(r.get("reason") or "").strip()[:200]
            ruled = evaluate_quietly(k, "pay_review", {**_facts(k, r["person_id"]), "raise_pct": pct, "reason": reason}, user)
            if not ruled.ok:
                raise ReviewError(f"{team[r['person_id']]['name']}: {ruled.error} (rule {ruled.error_rule}).", 422)
            lines.append({"person_id": r["person_id"], "name": team[r["person_id"]]["name"], "basic": team[r["person_id"]]["basic"], "raise_pct": pct,
                          "new_basic": ruled.outputs["new_basic"], "outside": ruled.outputs["outside"], "reason": reason})
        extra = float(sum(line["new_basic"] - line["basic"] for line in lines))
        ruled = k.pdp.evaluate("pay_review", {"total_pay": now["total_pay"], "total_raise": extra, "moved": now["moved"]}, actor=f"human:{user['id']}")
        if not ruled.ok:
            raise ReviewError(f"{ruled.error[0].upper()}{ruled.error[1:]} (rule {ruled.error_rule}).", 409)
        tries = sum(r["manager_id"] == person_id for r in reviews(k))
        review_id, outside = f"REV-{now['cycle']['id']}-{person_id}-{tries + 1}", [line for line in lines if line["outside"]]
        with k.store.tx() as conn:
            conn.execute("INSERT INTO pay_reviews VALUES (?,?,?,?,?,?,?,?)",
                         (review_id, now["cycle"]["id"], person_id, dumps(lines), now["total_pay"], extra, None, k.clock.now_iso()))
        try:
            starts = date.fromisoformat(now["cycle"]["from"])
            run_id = k.orchestrator.start(WORKFLOW, subject_id=None, principal=k.principal(user["id"]), inputs={
                "review_id": review_id, "manager": user["name"], "people": len(lines), "total_pay": now["total_pay"], "total_raise": extra, "moved": now["moved"],
                "outside": f"{len(outside)} outside the guideline, with reasons." if outside else "", "from_date": now["cycle"]["from"],
                "raise_text": rupees(extra), "from_text": f"{starts.day} {starts:%B %Y}"})
        except Exception:
            with k.store.tx() as conn:                 # nothing was sent, so the manager can send it again
                conn.execute("DELETE FROM pay_reviews WHERE id=?", (review_id,))
            raise
        with k.store.tx() as conn:
            conn.execute("UPDATE pay_reviews SET run_id=? WHERE id=?", (run_id, review_id))
    return page(k, user)


def ask_ai(k: Any, user: dict[str, Any]) -> dict[str, Any]:
    agent = Principal(id="agent:pay_review@v1", kind="agent", name="pay review agent", on_behalf_of=k.principal(user["id"]))
    result = k.executor.submit(ProposedAction(action="comp.budget_approve", args={}, workflow=WORKFLOW, idem_key=f"ai-pay:{user['id']}"), agent, None)
    return {"refused": result.outcome == "refused", "reason": result.reason}
