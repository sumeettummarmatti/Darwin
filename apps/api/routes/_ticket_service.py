"""Helpdesk tickets: raise one, the right team answers within a target, the person says whether it helped.

* Topics, teams and targets: policies/tickets. A ticket is seen by the person who raised it, the team that owns the
  topic, and the pack's `see_all` roles. Nobody else can tell it exists.
* Text that reads like harassment, a grievance or wrongdoing is never stored as a ticket: the same wording rules the chat
  uses send the person to Speak up. No model reads ticket text.
* Every move is in the history log, without the text.
"""
from __future__ import annotations

import threading
from datetime import datetime
from typing import Any

from apps.api.routes import _files as files
from apps.api.routes._private_words import sounds_private
from core import org
from core.audit import AuditEntry

SCHEMA = ("""CREATE TABLE IF NOT EXISTS tickets (id TEXT PRIMARY KEY, idem_key TEXT NOT NULL UNIQUE, user_id TEXT NOT NULL, name TEXT NOT NULL,
             topic TEXT NOT NULL, title TEXT NOT NULL, urgent INTEGER NOT NULL, state TEXT NOT NULL, taken_by TEXT, score INTEGER,
             created_at TEXT NOT NULL, closed_at TEXT)""",
          "CREATE TABLE IF NOT EXISTS ticket_messages (ticket_id TEXT NOT NULL, author TEXT NOT NULL, staff INTEGER NOT NULL, text TEXT NOT NULL, at TEXT NOT NULL)",
          # A file sent with a message. Only the person and the team that answers can open it.
          "CREATE TABLE IF NOT EXISTS ticket_files (message INTEGER PRIMARY KEY, ticket_id TEXT NOT NULL, file_id TEXT NOT NULL, name TEXT NOT NULL)")
_lock = threading.Lock()


class TicketError(Exception):
    def __init__(self, message: str, status: int = 400, private: bool = False):
        super().__init__(message)
        self.status, self.private = status, private


def _pack(k: Any) -> Any:
    return k.registry.pack("tickets", k.clock.today())


def _ready(k: Any) -> None:
    with k.store.tx() as conn:
        for statement in SCHEMA:
            conn.execute(statement)


def _hours(a: str, b: str) -> float:
    return (datetime.fromisoformat(b) - datetime.fromisoformat(a)).total_seconds() / 3600


def _log(k: Any, user: dict[str, Any], move: str, ticket_id: str, rules: Any = None) -> None:
    k.audit.append(AuditEntry(actor=k.principal(user["id"]).label, action=f"ticket.{move}", kind="step", outcome="ok",
                              policy_versions=[_pack(k).ref], rule_ids=rules.rule_ids if rules else [], inputs={"ticket": ticket_id}))


def _keep_private(k: Any, text: str) -> None:
    if sounds_private(k, text):
        raise TicketError("This sounds private, so it was not saved as a ticket. Use Speak up: it goes straight to the right person, "
                          "and you can stay anonymous.", 409, private=True)


def _view(k: Any, row: dict[str, Any]) -> dict[str, Any]:
    ruled = _pack(k).evaluate({"topic": row["topic"], "urgent": bool(row["urgent"]), "hours_open": _hours(row["created_at"], row["closed_at"] or k.clock.now_iso())})
    return {**row, "urgent": bool(row["urgent"]), **{f: ruled.outputs[f] for f in ("team", "target_hours", "late")}, "topic_label": _pack(k).tables["topics"][row["topic"]],
            "messages": k.store.query("SELECT m.author, m.staff, m.text, m.at, f.file_id, f.name AS file_name FROM ticket_messages m LEFT JOIN ticket_files f ON f.message=m.rowid "
                                      "WHERE m.ticket_id=? ORDER BY m.rowid", (row["id"],))}


def _file_of(k: Any, user: dict[str, Any], body: dict[str, Any]) -> tuple[str, str] | None:
    """Keep the file sent with a message, if there is one, and give its id and name."""
    if not body.get("file"):
        return None
    try:
        kept = files.keep(k, org.person_for_user(k, user) or user["id"], body["file"], "file")
    except files.FileRefused as exc:
        raise TicketError(str(exc), exc.status) from None
    return kept["id"], kept["name"]


def _say(conn: Any, ticket_id: str, author: str, staff: bool, text: str, at: str, kept: tuple[str, str] | None) -> None:
    message = conn.execute("INSERT INTO ticket_messages VALUES (?,?,?,?,?)", (ticket_id, author, int(staff), text, at)).lastrowid
    if kept:
        conn.execute("INSERT INTO ticket_files VALUES (?,?,?,?)", (message, ticket_id, *kept))


def file(k: Any, user: dict[str, Any], ticket_id: str, file_id: str) -> tuple[str, str, bytes]:
    _ready(k)
    row = k.store.one("SELECT t.* FROM tickets t JOIN ticket_files f ON f.ticket_id=t.id WHERE t.id=? AND f.file_id=?", (ticket_id, file_id))
    if not row or not (row["user_id"] == user["id"] or _answers(k, user, _view(k, row))):
        raise TicketError("There is no file like that for you to open.", 404)
    return files.fetch(k, file_id)


def _answers(k: Any, user: dict[str, Any], ticket: dict[str, Any]) -> bool:
    return ticket["user_id"] != user["id"] and bool(set(user["roles"]) & {ticket["team"], *_pack(k).tables["see_all"]["roles"]})


def page(k: Any, user: dict[str, Any]) -> dict[str, Any]:
    _ready(k)
    every = [_view(k, r) for r in k.store.query("SELECT * FROM tickets ORDER BY created_at DESC, rowid DESC")]
    desk = [t for t in every if _answers(k, user, t)]
    tables = _pack(k).tables
    on_desk = bool(set(user["roles"]) & {*tables["team"].values(), *tables["see_all"]["roles"]})
    closed = [t for t in desk if t["state"] == "closed"]
    scores = [t["score"] for t in closed if t["score"]]
    return {"topics": tables["topics"], "targets": tables["target_hours"], "urgent_hours": tables["urgent_hours"]["default"], "policy": _pack(k).ref, "mine": [t for t in every if t["user_id"] == user["id"]],
            "desk": sorted(desk, key=lambda t: (t["state"] == "closed", not t["late"])) if on_desk else None,
            "numbers": {"open": len(desk) - len(closed), "late": sum(t["late"] and t["state"] != "closed" for t in desk), "closed": len(closed),
                        "in_time": round(100 * sum(not t["late"] for t in closed) / len(closed)) if closed else None,
                        "score": round(sum(scores) / len(scores), 1) if scores else None} if on_desk else None}


def draft(k: Any, said: str) -> dict[str, Any] | None:
    """What somebody wrote in the chat, as a ticket they can check and send. Nothing is saved here."""
    ruled = _pack(k).evaluate({"said": " ".join("".join(c if c.isalnum() else " " for c in said.lower()).split())}).outputs
    if not ruled["wants_new"]:
        return None
    return {"topic": ruled["suggested_topic"], "title": said.strip().split(". ")[0][:80], "text": said.strip()[:2000], "topics": _pack(k).tables["topics"]}


def open_ticket(k: Any, user: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    title, text, key = (str(body.get(f) or "").strip() for f in ("title", "text", "idempotency_key"))
    if not key or not title or not text:
        raise TicketError("Give the ticket a title and say what you need.", 422)
    _keep_private(k, f"{title}. {text}")
    ruled = k.pdp.evaluate("tickets", {"topic": str(body.get("topic") or "")}, actor=f"human:{user['id']}")
    if not ruled.ok:
        raise TicketError(f"{(ruled.error_rule and ruled.error or 'choose what it is about from the list').capitalize()} (rule TK-G1).", 422)
    kept = _file_of(k, user, body)
    with _lock:
        _ready(k)
        if not k.store.one("SELECT 1 AS x FROM tickets WHERE idem_key=?", (f"{user['id']}:{key}",)):
            ticket_id, now = f"HLP-{k.store.one('SELECT COUNT(*) AS n FROM tickets')['n'] + 1001}", k.clock.now_iso()
            with k.store.tx() as conn:
                conn.execute("INSERT INTO tickets VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", (ticket_id, f"{user['id']}:{key}", user["id"], user["name"], body["topic"], title[:120],
                                                                                      int(bool(body.get("urgent"))), "open", None, None, now, None))
                _say(conn, ticket_id, user["name"], False, text[:2000], now, kept)
            _log(k, user, "raised", ticket_id, ruled)
    return page(k, user)


def move(k: Any, user: dict[str, Any], ticket_id: str, body: dict[str, Any]) -> dict[str, Any]:
    """take and close: the team. reply: both sides. reopen and score: the person who raised it."""
    with _lock:
        _ready(k)
        row = k.store.one("SELECT * FROM tickets WHERE id=?", (ticket_id,))
        ticket = _view(k, row) if row else None
        mine, staff = bool(ticket) and ticket["user_id"] == user["id"], bool(ticket) and _answers(k, user, ticket)
        if not (mine or staff):
            raise TicketError("There is no ticket like that for you to open.", 404)
        what, text, now = str(body.get("move") or ""), str(body.get("text") or "").strip()[:2000], k.clock.now_iso()
        closed = ticket["state"] == "closed"
        allowed = {"take": staff and not closed, "reply": not closed and bool(text), "close": staff and not closed and bool(text), "reopen": mine and closed, "score": mine and closed}
        if not allowed.get(what):
            raise TicketError("Write a reply first." if what in ("reply", "close") and not text else "That cannot be done on this ticket now.", 409)
        if text and mine:
            _keep_private(k, text)
        facts = {"days_closed": _hours(ticket["closed_at"], now) / 24} if what == "reopen" else {"score": body["score"] if isinstance(body.get("score"), int) else 0} if what == "score" else {}
        ruled = k.pdp.evaluate("tickets", facts, actor=f"human:{user['id']}")
        if not ruled.ok:
            raise TicketError(f"{ruled.error.capitalize()} (rule {ruled.error_rule}).", 409)
        change = {"take": ("state='open', taken_by=?", user["name"]), "close": ("state='closed', closed_at=?", now), "reopen": ("state='open', closed_at=?", None),
                  "score": ("score=?", body.get("score"))}.get(what)
        kept = _file_of(k, user, body) if what in ("reply", "close") else None
        with k.store.tx() as conn:
            if change:
                conn.execute(f"UPDATE tickets SET {change[0]} WHERE id=?", (change[1], ticket_id))
            if text and what in ("reply", "close"):
                _say(conn, ticket_id, user["name"], staff, text, now, kept)
        _log(k, user, what, ticket_id, ruled)
    return page(k, user)
