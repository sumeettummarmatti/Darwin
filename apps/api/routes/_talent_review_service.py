"""Talent review: where each person sits on two questions, results and room to grow, in their manager's words.

* A manager places the people who report to them. HR sees everyone and can also place people. Nobody sees their own place
  here, but it is part of the answer when they ask what we hold about them.
* No model is called, and no other module reads this table: it is for a conversation, not for pay, hiring or exits.
"""
from __future__ import annotations

import threading
from typing import Any

from apps.api.routes._kernel_record import NotRecorded, record_own
from apps.api.routes._private_words import sounds_private
from apps.api.routes._quiet_rules import evaluate_quietly
from core import org

SCHEMA = """CREATE TABLE IF NOT EXISTS talent_places (person_id TEXT PRIMARY KEY, results TEXT NOT NULL, growth TEXT NOT NULL, reason TEXT NOT NULL,
            placed_by TEXT NOT NULL, at TEXT NOT NULL)"""
_lock = threading.Lock()


class TalentReviewError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _in_view(k: Any, user: dict[str, Any], rules: Any) -> set[str]:
    me = org.person_for_user(k, user)
    active = {p["id"] for p in k.sor.people("employee") if p["attrs"].get("status") == "active"}
    sees_all = bool(set(user["roles"]) & set(rules.tables["see_all"]["roles"]))
    return (active if sees_all else active & set(org.reports_of(k, me)) if me else set()) - {me}


def page(k: Any, user: dict[str, Any]) -> dict[str, Any]:
    with k.store.tx() as conn:
        conn.execute(SCHEMA)
    rules = k.registry.pack("talent_review", k.clock.today())
    placed = {r["person_id"]: r for r in k.store.query("SELECT * FROM talent_places")}
    people = []
    for person_id in _in_view(k, user, rules):
        person = k.sor.person(person_id)
        people.append({"person_id": person_id, "name": person["display_name"], "role": person["attrs"].get("role_title"), "place": placed.get(person_id)})
    return {"policy": rules.ref, "results": rules.tables["results"], "growth": rules.tables["growth"], "next_step": rules.tables["next_step"],
            "people": sorted(people, key=lambda p: p["name"])}


def place(k: Any, user: dict[str, Any], person_id: str, body: dict[str, Any]) -> dict[str, Any]:
    with _lock:
        page(k, user)                                    # makes sure the table is there
        rules, me = k.registry.pack("talent_review", k.clock.today()), org.person_for_user(k, user)
        if person_id != me and person_id not in _in_view(k, user, rules):
            raise TalentReviewError("You can place people who report to you.", 404)
        said = {"results": str(body.get("results") or ""), "growth": str(body.get("growth") or ""), "reason": str(body.get("reason") or "").strip()[:300]}
        ruled = evaluate_quietly(k, "talent_review", {**said, "is_self": person_id == me, "private_words": sounds_private(k, said["reason"])}, user)
        if not ruled.ok:
            raise TalentReviewError(f"{ruled.error[0].upper()}{ruled.error[1:]} (rule {ruled.error_rule}).", 422)
        # The log is read by more people than this page is, so it does not say who was placed, or where.
        turn = k.store.one("SELECT COUNT(*) AS n FROM lifecycle_events WHERE person_id=? AND event='talent.placed'", (me,))["n"]
        try:
            record_own(k, user, "talent.placed", {"policy": ruled.pack_ref}, f"talent:{me}:{turn + 1}")
        except NotRecorded as exc:
            raise TalentReviewError(str(exc), 409) from None
        with k.store.tx() as conn:
            conn.execute("INSERT OR REPLACE INTO talent_places VALUES (?,?,?,?,?,?)", (person_id, *said.values(), user["name"], k.clock.now_iso()))
    return page(k, user)
