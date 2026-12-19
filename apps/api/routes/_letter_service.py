"""HR letters a person makes for themselves, and a check that a letter is real.

* Wording and who may have one: policies/letters. The facts come from the record, never from the person or an AI.
* A letter is kept exactly as it was made. Its code lets a colleague in HR confirm for a bank that it was issued and is
  unchanged: the answer gives the type, the date and the fingerprint, not the contents. There is no public check page.
"""
from __future__ import annotations

import hashlib
import secrets
from datetime import date
from typing import Any

from apps.api.routes import _payroll_service as payroll
from apps.api.routes._kernel_record import NotRecorded, record_own
from core import org

SCHEMA = """CREATE TABLE IF NOT EXISTS hr_letters (code TEXT PRIMARY KEY, person_id TEXT NOT NULL, letter TEXT NOT NULL, text TEXT NOT NULL, day TEXT NOT NULL)"""


class LetterError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _pack(k: Any) -> Any:
    return k.registry.pack("letters", k.clock.today())


def _ready(k: Any) -> None:
    with k.store.tx() as conn:
        conn.execute(SCHEMA)


def fingerprint(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:12]


def _long(day: str) -> str:
    d = date.fromisoformat(day)
    return f"{d.day} {d:%B %Y}"


def _rupees(amount: int) -> str:
    """Indian grouping: 1,40,000."""
    head, tail = str(amount)[:-3], str(amount)[-3:]
    while len(head) > 2:
        head, tail = head[:-2], f"{head[-2:]},{tail}"
    return f"₹{head},{tail}" if head else f"₹{tail}"


def page(k: Any, user: dict[str, Any]) -> dict[str, Any]:
    _ready(k)
    rules, me = _pack(k), org.person_for_user(k, user)
    return {"policy": rules.ref, "letters": [{"id": i, "label": row["label"], "for": row["for"]} for i, row in rules.tables["letters"].items()],
            "mine": [{**r, "label": rules.tables["letters"][r["letter"]]["label"], "fingerprint": fingerprint(r["text"])}
                     for r in k.store.query("SELECT * FROM hr_letters WHERE person_id=? ORDER BY day DESC, rowid DESC", (me or "",))]}


def make(k: Any, user: dict[str, Any], letter: str) -> dict[str, Any]:
    _ready(k)
    me, today = org.person_for_user(k, user), k.clock.today()
    person = k.sor.person(me) if me else None
    if not person:
        raise LetterError("Your sign-in has no employee record.", 404)
    attrs, basic = person["attrs"], payroll.basic_on(k, me, today)
    made = k.store.one("SELECT COUNT(*) AS n FROM hr_letters WHERE person_id=? AND day=?", (me, today))["n"]
    ruled = k.pdp.evaluate("letters", {"letter": letter if letter in _pack(k).tables["letters"] else "unknown", "status": attrs.get("status"), "has_pay": bool(basic), "made_today": made},
                           actor=f"human:{user['id']}")
    if not ruled.ok:
        raise LetterError(f"{ruled.error[0].upper()}{ruled.error[1:]} (rule {ruled.error_rule}).", 422)
    branch, company = org.branch_of(k, me) or {}, org.company(k) or {}
    facts = {"name": person["display_name"], "company": (org.entity_of(k, me) or company).get("name"), "joined": attrs.get("date_of_joining") and _long(str(attrs["date_of_joining"])),
             "role": attrs.get("role_title"), "city": branch.get("city") or attrs.get("location")}
    wording = _pack(k).tables["letters"][letter]["text"]
    if ruled.outputs["prints_pay"]:
        facts["basic"] = _rupees(int(basic))
    missing = [f for f, v in facts.items() if not v and f"{{{f}}}" in wording]
    if missing:                                             # a letter with a gap in it is worse than no letter
        raise LetterError("Your record is missing something this letter needs. Ask HR through the Helpdesk.", 409)
    text = wording.format(**facts)
    same = k.store.one("SELECT code FROM hr_letters WHERE person_id=? AND letter=? AND day=? AND text=?", (me, letter, today, text))
    if not same:                                            # asking twice on one day gives the same letter
        code = secrets.token_hex(5).upper()
        try:
            record_own(k, user, "letter.made", {"letter": letter, "fingerprint": fingerprint(text), "policy": ruled.pack_ref}, f"letter:{me}:{letter}:{today}:{fingerprint(text)}")
        except NotRecorded as exc:
            raise LetterError(str(exc), 409) from None
        with k.store.tx() as conn:
            conn.execute("INSERT INTO hr_letters VALUES (?,?,?,?,?)", (code, me, letter, text, today))
    return page(k, user)


def check(k: Any, code: str) -> dict[str, Any]:
    _ready(k)
    row = k.store.one("SELECT * FROM hr_letters WHERE code=?", (code.strip().upper(),))
    if not row:
        raise LetterError("We did not issue a letter with that code.", 404)
    return {"label": _pack(k).tables["letters"][row["letter"]]["label"], "day": row["day"], "fingerprint": fingerprint(row["text"])}
