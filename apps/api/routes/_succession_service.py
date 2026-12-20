"""Succession: for every person who leads a team, who could take over, and how soon.

* A leader's own manager names people for that leader's role. HR sees every plan and can also name people.
* Nobody sees the plan for their own role, or that they were named. The software never tells them.
* No model is called here. The policy only checks that a name comes with a reason.
"""
from __future__ import annotations

import threading
from typing import Any

from apps.api.routes._kernel_record import NotRecorded, record_own
from apps.api.routes import _talent_review_service as talent
from apps.api.routes._quiet_rules import evaluate_quietly
from core import org

SCHEMA = """CREATE TABLE IF NOT EXISTS successors (holder_id TEXT NOT NULL, person_id TEXT NOT NULL, ready TEXT NOT NULL, reason TEXT NOT NULL,
            named_by TEXT NOT NULL, at TEXT NOT NULL, PRIMARY KEY (holder_id, person_id))"""
_lock = threading.Lock()


class SuccessionError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _pack(k: Any) -> Any:
    return k.registry.pack("succession", k.clock.today())


def _in_view(k: Any, user: dict[str, Any]) -> set[str]:
    """The leaders whose plan this person may open: those below them, or every other one for HR. Never their own."""
    me = org.person_for_user(k, user)
    active = [p["id"] for p in k.sor.people("employee") if p["attrs"].get("status") == "active"]
    leaders = {p for p in active if org.reports_of(k, p)}
    sees_all = bool(set(user["roles"]) & set(_pack(k).tables["see_all"]["roles"]))
    return {p for p in leaders if p != me and (sees_all or bool(me) and org.is_above(k, me, p))}


def _beside(k: Any, named: list[dict[str, Any]], places: dict[str, str]) -> list[dict[str, Any]]:
    """What can be set side by side about the people named. Facts only: nobody is scored or put in order."""
    out = []
    for n in named:
        person = k.sor.person(n["person_id"])
        attrs, today = person["attrs"], k.clock.today()
        joined = str(attrs.get("date_of_joining") or today)
        months = (int(today[:4]) - int(joined[:4])) * 12 + int(today[5:7]) - int(joined[5:7])
        out.append({**n, "name": person["display_name"], "role": attrs.get("role_title"), "grade": attrs.get("grade"), "location": org.state_of(k, n["person_id"]),
                    "years_here": round(max(months, 0) / 12, 1), "leads": len(org.reports_of(k, n["person_id"])), "place": places.get(n["person_id"])})
    return out


def page(k: Any, user: dict[str, Any]) -> dict[str, Any]:
    with k.store.tx() as conn:
        conn.execute(SCHEMA)
    rules, me, out, below = _pack(k), org.person_for_user(k, user), [], set()
    view = talent.page(k, user)                 # only the people this viewer may already see there
    places = {p["person_id"]: f"{view['results'][p['place']['results']]}; {view['growth'][p['place']['growth']]}" for p in view["people"] if p["place"]}
    for holder in _in_view(k, user):
        person = k.sor.person(holder)
        # A person in HR who was named for a role is not shown that line.
        named = k.store.query("SELECT * FROM successors WHERE holder_id=? AND person_id!=? ORDER BY CASE ready WHEN 'now' THEN 0 WHEN 'year' THEN 1 ELSE 2 END, at", (holder, me or ""))
        out.append({"holder_id": holder, "holder": person["display_name"], "role": person["attrs"].get("role_title"), "team": len(org.reports_of(k, holder)),
                    "state": rules.evaluate({"names": len(named), "ready_now": sum(n["ready"] == "now" for n in named)}).outputs["state"],
                    "named": _beside(k, named, places)})
    if out:
        below = {p["id"] for p in k.sor.people("employee") if p["attrs"].get("status") == "active"} - {me}
    order = {"none": 0, "growing": 1, "covered": 2}
    return {"policy": rules.ref, "ready": rules.tables["ready"], "roles": sorted(out, key=lambda r: (order[r["state"]], -r["team"], r["holder"])),
            "people": sorted(({"id": p, "name": k.sor.person(p)["display_name"]} for p in below), key=lambda p: p["name"])}


def name(k: Any, user: dict[str, Any], holder: str, body: dict[str, Any]) -> dict[str, Any]:
    """Name somebody, or change what was said about them. `remove` takes the name off."""
    person_id, me = str(body.get("person_id") or ""), org.person_for_user(k, user)
    with _lock:
        plan = next((r for r in page(k, user)["roles"] if r["holder_id"] == holder), None)
        person = k.sor.person(person_id)
        if not plan or not person or person["kind"] != "employee" or person["attrs"].get("status") != "active":
            raise SuccessionError("You can plan for leaders below you, with people who work here.", 404)
        already, ruled = any(n["person_id"] == person_id for n in plan["named"]), None
        if body.get("remove"):
            sql, args = "DELETE FROM successors WHERE holder_id=? AND person_id=?", (holder, person_id)
        else:
            ready, reason = str(body.get("ready") or ""), str(body.get("reason") or "").strip()[:300]
            ruled = evaluate_quietly(k, "succession", {"ready": ready, "reason": reason, "is_holder": person_id == holder, "is_self": person_id == me,
                                                  "names": len(plan["named"]) - already}, user)
            if not ruled.ok:
                raise SuccessionError(f"{ruled.error[0].upper()}{ruled.error[1:]} (rule {ruled.error_rule}).", 422)
            sql = "INSERT INTO successors VALUES (?,?,?,?,?,?) ON CONFLICT(holder_id, person_id) DO UPDATE SET ready=excluded.ready, reason=excluded.reason, named_by=excluded.named_by, at=excluded.at"
            args = (holder, person_id, ready, reason, user["name"], k.clock.now_iso())
        # The log is read by more people than the plan is, so it does not say who was named.
        turn = k.store.one("SELECT COUNT(*) AS n FROM lifecycle_events WHERE person_id=? AND event='succession.changed'", (me,))["n"]
        try:
            record_own(k, user, "succession.changed", {"role_of": holder}, f"succession:{me}:{turn + 1}")
        except NotRecorded as exc:
            raise SuccessionError(str(exc), 409) from None
        with k.store.tx() as conn:
            conn.execute(sql, args)
    return page(k, user)
