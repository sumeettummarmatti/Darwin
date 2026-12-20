"""Keys for other systems. A key reads the totals it was given and nothing else.

* Only a fingerprint of the key is kept. The key itself is shown once, when it is made.
* Every read runs as the person who made the key, so it can never see more than they can, and stops if they leave the role.
* Small groups are joined together before anything is sent, so that a total never points at one person.
"""
from __future__ import annotations

import hashlib
import secrets
import threading
from datetime import date, timedelta
from typing import Any

from apps.api.routes import _reports_service as reports
from core.audit import AuditEntry
from core.db import dumps, loads

SCHEMA = ("""CREATE TABLE IF NOT EXISTS outside_keys (id TEXT PRIMARY KEY, name TEXT NOT NULL, fingerprint TEXT NOT NULL UNIQUE, reads TEXT NOT NULL,
             user_id TEXT NOT NULL, by_name TEXT NOT NULL, last_day TEXT NOT NULL, off_at TEXT, at TEXT NOT NULL)""",
          "CREATE TABLE IF NOT EXISTS outside_calls (key_id TEXT NOT NULL, read TEXT NOT NULL, ok INTEGER NOT NULL, at TEXT NOT NULL)")
_lock = threading.Lock()


class OutsideError(Exception):
    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


def _pack(k: Any) -> Any:
    return k.registry.pack("outside_access", k.clock.today())


def _ready(k: Any) -> None:
    with k.store.tx() as conn:
        for statement in SCHEMA:
            conn.execute(statement)


def _can_make(k: Any, user: dict[str, Any]) -> bool:
    return bool(set(user["roles"]) & set(_pack(k).tables["makers"]["roles"]))


def _check(k: Any, actor: str, status: int = 422, **facts: Any) -> None:
    ruled = k.pdp.evaluate("outside_access", facts, actor=actor)
    if not ruled.ok:
        raise OutsideError(f"{ruled.error[0].upper()}{ruled.error[1:]} (rule {ruled.error_rule}).", status)


def _log(k: Any, actor: str, move: str, outcome: str = "ok", **inputs: Any) -> None:
    k.audit.append(AuditEntry(actor=actor, action=f"outside_access.{move}", kind="step", outcome=outcome, policy_versions=[_pack(k).ref], inputs=inputs))


def _fingerprint(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


# ── for the HR head ─────────────────────────────────────────────────────────────

def page(k: Any, user: dict[str, Any]) -> dict[str, Any]:
    _ready(k)
    _check(k, f"human:{user['id']}", 403, can_make=_can_make(k, user))
    tables, today = _pack(k).tables, k.clock.today()
    keys = []
    for row in k.store.query("SELECT * FROM outside_keys ORDER BY at DESC, rowid DESC"):
        calls = k.store.one("SELECT COUNT(*) AS n, SUM(ok=0) AS refused, MAX(at) AS last FROM outside_calls WHERE key_id=?", (row["id"],))
        keys.append({"id": row["id"], "name": row["name"], "by_name": row["by_name"], "last_day": row["last_day"], "reads": [tables["reads"][r]["label"] for r in loads(row["reads"], [])],
                     "state": "off" if row["off_at"] else "ended" if row["last_day"] < today else "on", "calls": calls["n"], "refused": calls["refused"] or 0, "last": calls["last"]})
    return {"policy": _pack(k).ref, "keys": keys, "limits": tables["limits"], "reads": {i: r["label"] for i, r in tables["reads"].items()}}


def make(k: Any, user: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    """Make a key. The answer is the only place the key is ever shown."""
    name, reads = str(body.get("name") or "").strip(), list(dict.fromkeys(str(r) for r in body.get("reads") or []))
    try:
        days = int(body.get("days") or 0)
    except (TypeError, ValueError):
        days = 0
    allowed, can_make = _pack(k).tables["reads"], _can_make(k, user)
    _check(k, f"human:{user['id']}", 422 if can_make else 403, can_make=can_make, name_length=len(name), reads=len(reads), unknown_reads=sum(r not in allowed for r in reads), days=days)
    with _lock:
        _ready(k)
        today = k.clock.today()
        if k.store.one("SELECT 1 AS x FROM outside_keys WHERE name=? AND off_at IS NULL AND last_day>=?", (name, today)):
            raise OutsideError("That system already has a key. Switch the old one off first, then make a new one.", 409)
        key, key_id = f"hra_{secrets.token_urlsafe(32)}", f"KEY-{k.store.one('SELECT COUNT(*) AS n FROM outside_keys')['n'] + 1}"
        with k.store.tx() as conn:
            conn.execute("INSERT INTO outside_keys (id, name, fingerprint, reads, user_id, by_name, last_day, at) VALUES (?,?,?,?,?,?,?,?)",
                         (key_id, name, _fingerprint(key), dumps(reads), user["id"], user["name"], (date.fromisoformat(today) + timedelta(days=days)).isoformat(), k.clock.now_iso()))
        _log(k, f"human:{user['id']}", "key_made", key=key_id, reads=reads, days=days)
    return {**page(k, user), "new_key": key}


def switch_off(k: Any, user: dict[str, Any], key_id: str) -> dict[str, Any]:
    """For good. A key that was switched off never works again."""
    _check(k, f"human:{user['id']}", 403, can_make=_can_make(k, user))
    _ready(k)
    with k.store.tx() as conn:
        changed = conn.execute("UPDATE outside_keys SET off_at=? WHERE id=? AND off_at IS NULL", (k.clock.now_iso(), key_id)).rowcount
    if changed:
        _log(k, f"human:{user['id']}", "key_switched_off", key=key_id)
    return page(k, user)


# ── for the other system ────────────────────────────────────────────────────────

def _join_small(rows: list[dict[str, Any]], smallest: int) -> list[dict[str, Any]]:
    """Add the smallest groups together until the joined one is big enough."""
    left = sorted(({"group": r["label"], "people": r["people"]} for r in rows if r["people"]), key=lambda r: -r["people"])
    joined = 0
    while left and (left[-1]["people"] < smallest or 0 < joined < smallest):
        joined += left.pop()["people"]
    return left + ([{"group": "Smaller groups together", "people": joined}] if joined >= smallest else [])


def read(k: Any, key: str | None, what: str) -> dict[str, Any]:
    _ready(k)
    row = k.store.one("SELECT * FROM outside_keys WHERE fingerprint=?", (_fingerprint(key or ""),))
    if not row or row["off_at"] or row["last_day"] < k.clock.today():
        raise OutsideError("This key does not work. Ask the HR team for a new one.", 401)
    now, actor = k.clock.now(), f"system:{row['id']}"
    with _lock:
        used = k.store.one("SELECT COUNT(*) AS n FROM outside_calls WHERE key_id=? AND ok=1 AND at>?", (row["id"], (now - timedelta(hours=1)).isoformat()))["n"]
        maker = next((u for u in k.users() if u["id"] == row["user_id"]), None)
        try:
            _check(k, actor, 429, calls_this_hour=used)
            if what not in loads(row["reads"], []):
                raise OutsideError("This key was not given that.", 403)
            if not maker or not _can_make(k, maker):
                raise OutsideError("The person who made this key can no longer share this.", 403)
        except OutsideError:
            _note(k, row["id"], what, False)
            _log(k, actor, "read", "refused", read=what[:60])
            raise
        _note(k, row["id"], what, True)
    tables = _pack(k).tables
    share = tables["reads"][what]
    result = reports.run(k, maker, {"report": share["report"], **({"group_by": share["group_by"]} if share["group_by"] else {})})
    _log(k, actor, "read", read=what)
    return {"what": share["label"], "as_of": result["as_of"], "groups": _join_small(result["rows"], tables["smallest_group"]["people"])}


def _note(k: Any, key_id: str, what: str, ok: bool) -> None:
    with k.store.tx() as conn:
        conn.execute("INSERT INTO outside_calls VALUES (?,?,?,?)", (key_id, what[:60], int(ok), k.clock.now_iso()))
