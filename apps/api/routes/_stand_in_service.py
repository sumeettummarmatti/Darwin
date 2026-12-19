"""Stand-ins: while someone is away, a colleague with the same role can take their everyday approvals.

* The approval chain on each waiting request names who may decide. A handover adds the stand-in to that list, only for
  requests policies/stand_in allows and only where the stand-in holds the role the step asks for.
* The person away can still decide. The receipt always names whoever did.
* `apply` works out the right list from scratch each time, so it is safe to repeat and it also takes people off again.
"""
from __future__ import annotations

import threading
from datetime import date
from typing import Any

from apps.api.routes._kernel_record import record_own
from core.audit import AuditEntry
from core.clock import new_id

SCHEMA = """CREATE TABLE IF NOT EXISTS stand_ins (
    id TEXT PRIMARY KEY, user_id TEXT NOT NULL, stand_in TEXT NOT NULL, first_day TEXT NOT NULL, last_day TEXT NOT NULL, ended INTEGER NOT NULL DEFAULT 0)"""
NOT_A_DECIDER = {"employee", "candidate"}
_lock = threading.Lock()


class StandInError(Exception):
    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


def _pack(k: Any) -> Any:
    return k.registry.pack("stand_in", k.clock.today())


def _ready(k: Any) -> None:
    with k.store.tx() as conn:
        conn.execute(SCHEMA)


def _roles(user: dict[str, Any]) -> set[str]:
    return set(user["roles"]) - NOT_A_DECIDER


def _between(k: Any, column: str, user_id: str, first: str, last: str) -> list[dict[str, Any]]:
    return k.store.query(f"SELECT * FROM stand_ins WHERE {column}=? AND ended=0 AND first_day<=? AND last_day>=?", (user_id, last, first))


def page(k: Any, user: dict[str, Any]) -> dict[str, Any]:
    _ready(k)
    today, names = k.clock.today(), {u["id"]: u["name"] for u in k.users()}
    show = lambda r: {"id": r["id"], "who": names.get(r["user_id"]), "stand_in": names.get(r["stand_in"]), "first_day": r["first_day"], "last_day": r["last_day"], "now": r["first_day"] <= today}   # noqa: E731
    rows = k.store.query("SELECT * FROM stand_ins WHERE ended=0 AND last_day>=? ORDER BY first_day", (today,))
    people = [{"id": u["id"], "name": u["name"]} for u in k.users() if u["id"] != user["id"] and _roles(u) & _roles(user)]
    return {"mine": [show(r) for r in rows if r["user_id"] == user["id"]], "for_me": [show(r) for r in rows if r["stand_in"] == user["id"]], "people": people, "today": today}


def hand_over(k: Any, user: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    _ready(k)
    stand_in = next((u for u in k.users() if u["id"] == body.get("stand_in")), None)
    try:
        first, last = date.fromisoformat(str(body.get("first_day"))), date.fromisoformat(str(body.get("last_day")))
    except ValueError:
        raise StandInError("Choose the first and last day.") from None
    if not stand_in:
        raise StandInError("Choose a stand-in.")
    with _lock:      # two clicks must not leave two stand-ins for the same days
        days = (first.isoformat(), last.isoformat())
        ruled = _pack(k).evaluate({"days": (last - first).days + 1, "starts_in_days": (first - date.fromisoformat(k.clock.today())).days, "is_self": stand_in["id"] == user["id"],
                                   "shares_role": stand_in["id"] == user["id"] or bool(_roles(stand_in) & _roles(user)), "stand_in_away": bool(_between(k, "user_id", stand_in["id"], *days)),
                                   "overlap": bool(_between(k, "user_id", user["id"], *days))})
        if ruled.error:
            raise StandInError(f"{ruled.error[0].upper()}{ruled.error[1:]}.")
        # Someone already standing in for others on those days cannot pass that on.
        if _between(k, "stand_in", user["id"], *days):
            raise StandInError("You are standing in for someone on some of those days. Ask them to choose another person first.")
        row = {"id": new_id("stand"), "user_id": user["id"], "stand_in": stand_in["id"], "first_day": days[0], "last_day": days[1]}
        record_own(k, user, "approvals.handed_over", {"stand_in": stand_in["id"], "first_day": days[0], "last_day": days[1]}, f"stand-in:{row['id']}")
        with k.store.tx() as conn:
            conn.execute("INSERT INTO stand_ins (id, user_id, stand_in, first_day, last_day) VALUES (:id,:user_id,:stand_in,:first_day,:last_day)", row)
    apply(k)
    return page(k, user)


def take_back(k: Any, user: dict[str, Any], handover_id: str) -> dict[str, Any]:
    _ready(k)
    row = k.store.one("SELECT * FROM stand_ins WHERE id=? AND user_id=?", (handover_id, user["id"]))
    if not row:
        raise StandInError("That handover is not yours.", 404)
    if not row["ended"]:
        record_own(k, user, "approvals.taken_back", {"stand_in": row["stand_in"]}, f"stand-in-end:{handover_id}")
        with k.store.tx() as conn:
            conn.execute("UPDATE stand_ins SET ended=1 WHERE id=?", (handover_id,))
    apply(k)
    return page(k, user)


def apply(k: Any) -> None:
    """Make every waiting request name the right people for today."""
    _ready(k)
    today, users, pack = k.clock.today(), {u["id"]: u for u in k.users()}, _pack(k)
    with _lock:
        active = {r["user_id"]: r["stand_in"] for r in k.store.query("SELECT * FROM stand_ins WHERE ended=0 AND first_day<=? AND last_day>=?", (today, today))}
        for item in k.queue.list("open", 100_000):
            chain = item["packet"].get("approver_chain")
            if not chain or not (active or any(s.get("stand_ins") for s in chain["steps"])) or not pack.evaluate({"action": item.get("action")}).outputs["handed_over"]:
                continue
            if sum([_set_step(step, active, users, chain.get("excluded_users") or []) for step in chain["steps"]]):
                k.queue.update_packet(item["id"], item["packet"])
                k.audit.append(AuditEntry(actor="system", action="approvals.stand_in", kind="step", outcome="ok", run_id=item["run_id"], step_id=item["step_id"], policy_versions=[pack.ref], rule_ids=["SI-001"],
                                          inputs={"queue_id": item["id"], "stand_ins": [s.get("stand_ins") or {} for s in chain["steps"]]}))


def _set_step(step: dict[str, Any], active: dict[str, str], users: dict[str, Any], excluded: list[str]) -> bool:
    """Put today's stand-ins on one step. True when it changed. A step that names nobody is open to the role already."""
    before = step.get("stand_ins") or {}
    named = [u for u in step.get("users") or [] if u not in before]
    now = {active[u]: u for u in named if u in active and active[u] not in excluded and active[u] not in named and step["role"] in users[active[u]]["roles"]}
    if now == before:
        return False
    step["users"], step["stand_ins"] = named + list(now), now
    step["names"] = [users[u]["name"] for u in named] + [f"{users[s]['name']} (for {users[u]['name']})" for s, u in now.items()]
    return True
