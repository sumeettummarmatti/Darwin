"""What the assistant tells a person in Teams without being asked, and the conversation they come back to.

Nothing here decides or sends anything outside. News is read from records that already exist (a decided request, an
answered ticket, an item waiting), so it cannot disagree with the page it opens.
"""

from __future__ import annotations

from typing import Any

from apps.api.routes import _teams_service as teams
from core import intents
from core.audit import AuditEntry
from core.db import loads

SCHEMA = """
CREATE TABLE IF NOT EXISTS teams_chat (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT NOT NULL, said TEXT NOT NULL, reply TEXT NOT NULL, at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS teams_seen (user_id TEXT PRIMARY KEY, at TEXT NOT NULL)
"""
PAGES = {"leave": "leave", "leave_encashment": "leave", "expense_claim": "expenses", "travel_request": "expenses", "attendance_request": "attendance",
         "hours_request": "hours", "form_request": "forms", "career_move": "career", "pay_extra": "pay"}
NAMES = {"leave": "leave request", "leave_encashment": "request to be paid for leave", "expense_claim": "expense claim", "travel_request": "trip request",
         "attendance_request": "attendance correction", "hours_request": "shift or hours request", "form_request": "form", "career_move": "move to a new role",
         "pay_extra": "bonus, arrears or loan request"}
NOT_KEPT = "(Not kept: this could be private)"


def ensure_tables(k: Any) -> None:
    with k.store.tx() as conn:
        for statement in SCHEMA.split(";"):
            conn.execute(statement)


def _decided(k: Any, user: dict[str, Any]) -> list[dict[str, Any]]:
    """This person's own requests that somebody has finished deciding. The note stays on the page, not in a pop-up."""
    out, rules = [], teams.pack(k)
    for run in k.store.query("SELECT id, workflow, status, closed_at FROM workflow_runs WHERE subject=? AND closed_at IS NOT NULL ORDER BY closed_at DESC LIMIT 40",
                             (user.get("person_id"),)):
        if not rules.evaluate({"workflow": run["workflow"]}).outputs.get("tell_person") or run["status"] not in ("completed", "rejected"):
            continue
        last = k.store.one("SELECT r.approver FROM receipts r JOIN human_queue q ON q.id=r.queue_id WHERE q.run_id=? ORDER BY r.decided_at DESC LIMIT 1", (run["id"],))
        if last is None:
            continue                       # the rules settled it at once, and the person was told then
        said = "was approved" if run["status"] == "completed" else "was turned down"
        out.append({"id": run["id"], "kind": "decided", "at": run["closed_at"], "page": PAGES[run["workflow"]], "ok": run["status"] == "completed",
                    "text": f"Your {NAMES[run['workflow']]} {said} by {loads(last['approver'], {}).get('name') or 'a manager'}."})
    return out


def _tickets(k: Any, user: dict[str, Any]) -> list[dict[str, Any]]:
    if not k.store.one("SELECT 1 AS x FROM sqlite_master WHERE type='table' AND name='ticket_messages'"):
        return []
    rows = k.store.query("SELECT t.id, t.title, m.at, m.author FROM ticket_messages m JOIN tickets t ON t.id=m.ticket_id WHERE t.user_id=? AND m.staff=1 "
                         "ORDER BY m.at DESC LIMIT 20", (user["id"],))
    return [{"id": f"{r['id']}:{r['at']}", "kind": "ticket", "at": r["at"], "page": "tickets", "ok": True,
             "text": f"There is an answer on your ticket “{r['title']}”."} for r in rows]


def _waiting(k: Any, user: dict[str, Any]) -> list[dict[str, Any]]:
    rules = teams.pack(k)
    return [{"id": i["id"], "kind": "waiting", "at": i["created_at"], "ok": True, "text": i["question"] or i["title"],
             "page": rules.evaluate({"action": i.get("action")}).outputs.get("open_page") or "inbox"} for i in teams.items_for(k, user)]


def feed(k: Any, user: dict[str, Any]) -> dict[str, Any]:
    ensure_tables(k)
    news = _decided(k, user) + _tickets(k, user) if user.get("person_id") else []
    activity = sorted(news + _waiting(k, user), key=lambda a: a["at"], reverse=True)[:40]
    seen = (k.store.one("SELECT at FROM teams_seen WHERE user_id=?", (user["id"],)) or {"at": ""})["at"]
    history = [dict(r) for r in k.store.query("SELECT said, reply, at FROM teams_chat WHERE user_id=? ORDER BY id DESC LIMIT 50", (user["id"],))][::-1]
    return {"activity": [{**a, "new": a["at"] > seen} for a in activity], "unread": sum(a["at"] > seen for a in activity), "history": history}


def mark_seen(k: Any, user: dict[str, Any]) -> None:
    ensure_tables(k)
    with k.store.tx() as conn:
        conn.execute("INSERT INTO teams_seen (user_id, at) VALUES (?,?) ON CONFLICT(user_id) DO UPDATE SET at=excluded.at", (user["id"], k.clock.now_iso()))


def _may_keep(k: Any, user: dict[str, Any], text: str) -> bool:
    """Only words the rules clearly understood as everyday HR are kept. A complaint, or anything unclear, is not."""
    intent = intents.understood(k, f"human:{user['id']}", text)
    if intent == "helpdesk.answer" and not k.matcher.available:
        return False                       # no rule knew it, and the model that notices complaints is not here to check
    return intent not in (None, "route_only")


def remember(k: Any, user: dict[str, Any], said: str, reply: str, opened_card: bool = False) -> bool:
    """Keep one exchange, so the conversation is still there after a reload. Returns whether the words were kept."""
    ensure_tables(k)
    said, reply = said.strip()[:500], reply.strip()[:1500]
    keep = opened_card or _may_keep(k, user, said)
    with k.store.tx() as conn:
        conn.execute("INSERT INTO teams_chat (user_id, said, reply, at) VALUES (?,?,?,?)",
                     (user["id"], said if keep else NOT_KEPT, reply if keep else "", k.clock.now_iso()))
    return keep


def forget(k: Any, user: dict[str, Any]) -> None:
    """The person clears their own conversation. The history log still says that it happened."""
    ensure_tables(k)
    with k.store.tx() as conn:
        conn.execute("DELETE FROM teams_chat WHERE user_id=?", (user["id"],))
    k.audit.append(AuditEntry(actor=f"human:{user['id']}", action="teams.chat_cleared", kind="step", outcome="ok", inputs={"channel": teams.CHANNEL}))
