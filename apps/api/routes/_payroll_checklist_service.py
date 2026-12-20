"""The checklist for a month's pay. A tick says who looked and when; it never changes a figure and never signs anything."""
from __future__ import annotations

from typing import Any

from apps.api.routes import _payroll_service as payroll
from core.audit import AuditEntry

SCHEMA = """CREATE TABLE IF NOT EXISTS payroll_checklist (month TEXT NOT NULL, item TEXT NOT NULL, by_name TEXT NOT NULL, at TEXT NOT NULL,
    PRIMARY KEY (month, item))"""


def _ready(k: Any) -> None:
    with k.store.tx() as conn:
        conn.execute(SCHEMA)


def _state(k: Any, month: str) -> str:
    return next((r["state"] for r in payroll.runs(k) if r["month"] == month and r["state"] != "turned_down"), "draft")


def page(k: Any, user: dict[str, Any], month: str) -> dict[str, Any]:
    if not payroll._may(k, user, "view_roles"):
        raise payroll.PayrollError("Only HR operations, the HR Head and Finance see the pay run.", 403)
    payroll._month(month)
    _ready(k)
    rules = k.registry.pack("payroll_checklist", k.clock.today())
    ticked = {r["item"]: r for r in k.store.query("SELECT * FROM payroll_checklist WHERE month=?", (month,))}
    items = [{"id": i, "text": text, "by": ticked[i]["by_name"] if i in ticked else None, "at": ticked[i]["at"] if i in ticked else None}
             for i, text in rules.tables["items"].items()]
    return {"month": month, "items": items, "left": sum(not i["by"] for i in items), "policy": rules.ref,
            "may_tick": bool(set(user["roles"]) & set(rules.tables["may_tick"]["roles"])) and _state(k, month) == "draft"}


def tick(k: Any, user: dict[str, Any], month: str, item: str, done: bool) -> dict[str, Any]:
    """Tick or untick one line. Doing it twice changes nothing, and it closes once the month has gone to Finance."""
    before = page(k, user, month)
    if not before["may_tick"]:
        raise payroll.PayrollError("The checklist is ticked by HR before the month goes to Finance.", 403)
    ruled = k.registry.pack("payroll_checklist", k.clock.today()).evaluate({"item": item})
    if not ruled.ok:
        raise payroll.PayrollError(f"{ruled.error[0].upper()}{ruled.error[1:]} (rule {ruled.error_rule}).", 422)
    if bool(next(i for i in before["items"] if i["id"] == item)["by"]) == done:
        return before
    with k.store.tx() as conn:
        if done:
            conn.execute("INSERT OR IGNORE INTO payroll_checklist VALUES (?,?,?,?)", (month, item, user["name"], k.clock.now_iso()))
        else:
            conn.execute("DELETE FROM payroll_checklist WHERE month=? AND item=?", (month, item))
    k.audit.append(AuditEntry(actor=f"human:{user['id']}", action="payroll.checklist.ticked" if done else "payroll.checklist.unticked", kind="human",
                              outcome="ok", inputs={"month": month, "item": item}, policy_versions=[before["policy"]]))
    return page(k, user, month)
