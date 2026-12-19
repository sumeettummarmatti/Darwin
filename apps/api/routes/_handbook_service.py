"""Company policies: HR publishes them, people read and sign, HR sees who has not.

* Publishing a changed text makes a new version, and everybody it is for signs again.
* A signature names the version and the fingerprint of the exact text the person was shown.
* New joiners sign before their first day with the same page.
"""
from __future__ import annotations

import hashlib
import threading
from datetime import date
from typing import Any

from apps.api.routes._kernel_record import NotRecorded, record_own
from core import org

SCHEMA = ("""CREATE TABLE IF NOT EXISTS handbook (id TEXT NOT NULL, version INTEGER NOT NULL, title TEXT NOT NULL, text TEXT NOT NULL, audience TEXT NOT NULL,
             fingerprint TEXT NOT NULL, by_name TEXT NOT NULL, at TEXT NOT NULL, PRIMARY KEY (id, version))""",
          """CREATE TABLE IF NOT EXISTS handbook_signatures (policy_id TEXT NOT NULL, version INTEGER NOT NULL, person_id TEXT NOT NULL, fingerprint TEXT NOT NULL,
             at TEXT NOT NULL, PRIMARY KEY (policy_id, version, person_id))""")
_lock = threading.Lock()


class HandbookError(Exception):
    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


def _pack(k: Any) -> Any:
    return k.registry.pack("handbook", k.clock.today())


def _me(k: Any, user: dict[str, Any]) -> str:
    with k.store.tx() as conn:
        for statement in SCHEMA:
            conn.execute(statement)
    me = org.person_for_user(k, user)
    if not me:
        raise HandbookError("Your sign-in has no employee record, so there is nothing to sign.", 404)
    return me


def _check(k: Any, user: dict[str, Any], **facts: Any) -> None:
    ruled = k.pdp.evaluate("handbook", facts, actor=f"human:{user['id']}")
    if not ruled.ok:
        raise HandbookError(f"{ruled.error[0].upper()}{ruled.error[1:]} (rule {ruled.error_rule}).")


def _current(k: Any) -> list[dict[str, Any]]:
    return k.store.query("SELECT * FROM handbook h WHERE version=(SELECT MAX(version) FROM handbook x WHERE x.id=h.id) ORDER BY title")


def _must_sign(k: Any, policy: dict[str, Any], person: dict[str, Any]) -> bool:
    return _pack(k).evaluate({"audience": policy["audience"], "is_joiner": person["attrs"].get("status") == "pre_joining"}).outputs["must_sign"]


def _may_publish(k: Any, user: dict[str, Any]) -> bool:
    return bool(set(user["roles"]) & set(_pack(k).tables["publishers"]["roles"]))


def page(k: Any, user: dict[str, Any]) -> dict[str, Any]:
    me, tables, today = _me(k, user), _pack(k).tables, date.fromisoformat(k.clock.today())
    person, policies = k.sor.person(me), _current(k)
    signed = {(s["policy_id"], s["version"], s["person_id"]): s["at"] for s in k.store.query("SELECT * FROM handbook_signatures")}
    publisher = _may_publish(k, user)
    staff = [p for p in k.sor.people() if p["attrs"].get("status") in ("active", "pre_joining")] if publisher else []
    rows = []
    for p in policies:
        must, at = _must_sign(k, p, person), signed.get((p["id"], p["version"], me))
        if not (must or at or publisher):
            continue
        row = {**{f: p[f] for f in ("id", "version", "title", "text", "audience", "fingerprint", "by_name", "at")}, "must_sign": must and not at, "signed_at": at}
        if publisher:
            asked = [x for x in staff if _must_sign(k, p, x)]
            missing = [x["display_name"] for x in asked if (p["id"], p["version"], x["id"]) not in signed]
            late = _pack(k).evaluate({"waiting_days": (today - date.fromisoformat(p["at"][:10])).days}).outputs["late"]
            row |= {"asked": len(asked), "missing": sorted(missing), "late": late and bool(missing)}
        rows.append(row)
    return {"policy": _pack(k).ref, "can_publish": publisher, "audiences": tables["audiences"], "days_to_sign": tables["limits"]["days_to_sign"],
            "policies": sorted(rows, key=lambda r: (not r["must_sign"], r["title"]))}


def publish(k: Any, user: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    """A new policy, or a new version of one. Sending the same text again changes nothing."""
    me = _me(k, user)
    title, text, audience = (str(body.get(f) or "").strip() for f in ("title", "text", "audience"))
    _check(k, user, can_publish=_may_publish(k, user), title_length=len(title), text_length=len(text), audience=audience)
    fingerprint = hashlib.sha256(f"{title}\n{audience}\n{text}".encode()).hexdigest()[:16]
    with _lock:
        rows = _current(k)
        known = next((p for p in rows if p["id"] == body.get("id")), None)
        if body.get("id") and not known:
            raise HandbookError("There is no policy like that.", 404)
        if any(p["fingerprint"] == fingerprint for p in rows):
            return page(k, user)
        policy_id, version = (known["id"], known["version"] + 1) if known else (f"POL-{len(rows) + 1}", 1)
        _record(k, user, "handbook.published", {"policy": policy_id, "version": version, "fingerprint": fingerprint}, f"handbook:{policy_id}:{version}:{fingerprint}")
        with k.store.tx() as conn:
            conn.execute("INSERT INTO handbook VALUES (?,?,?,?,?,?,?,?)", (policy_id, version, title[:120], text, audience, fingerprint, k.sor.person(me)["display_name"], k.clock.now_iso()))
    return page(k, user)


def _record(k: Any, user: dict[str, Any], event: str, payload: dict[str, Any], key: str) -> None:
    try:
        record_own(k, user, event, payload, key)
    except NotRecorded as exc:
        raise HandbookError(str(exc), 409) from None


def sign(k: Any, user: dict[str, Any], policy_id: str, body: dict[str, Any]) -> dict[str, Any]:
    me = _me(k, user)
    policy = next((p for p in _current(k) if p["id"] == policy_id), None)
    if not policy or not _must_sign(k, policy, k.sor.person(me)):
        raise HandbookError("There is no policy like that for you to sign.", 404)
    _check(k, user, read_to_end=body.get("read_to_end") is True, current=body.get("fingerprint") == policy["fingerprint"])
    with _lock:
        _record(k, user, "handbook.signed", {"policy": policy_id, "version": policy["version"], "fingerprint": policy["fingerprint"]}, f"handbook:signed:{policy_id}:{policy['version']}:{me}")
        with k.store.tx() as conn:
            conn.execute("INSERT OR IGNORE INTO handbook_signatures VALUES (?,?,?,?,?)", (policy_id, policy["version"], me, policy["fingerprint"], k.clock.now_iso()))
    return page(k, user)
