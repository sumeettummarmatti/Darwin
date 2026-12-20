"""Awards: badges and points from thanks, nominations, winners chosen by HR, and gifts for points.

* Points are worked out from what happened (thanks received, awards won, gifts asked for); no balance is stored or edited.
* A person in HR chooses every winner, and not for a nomination they made or received. No model is called.
* Every move goes through the kernel first (`_kernel_record.py`), without the words of a nomination.
"""
from __future__ import annotations

import threading
from collections import Counter
from typing import Any

from apps.api.routes import _together_service as together
from apps.api.routes._kernel_record import NotRecorded, record_own
from apps.api.routes._private_words import sounds_private
from core import org

SCHEMA = ("""CREATE TABLE IF NOT EXISTS award_nominations (id TEXT PRIMARY KEY, quarter TEXT NOT NULL, award TEXT NOT NULL, person_id TEXT NOT NULL, by_user TEXT NOT NULL,
             by_name TEXT NOT NULL, reason TEXT NOT NULL, at TEXT NOT NULL, won_at TEXT, chosen_by TEXT, UNIQUE (quarter, award, person_id, by_user))""",
          "CREATE TABLE IF NOT EXISTS award_gifts (id TEXT PRIMARY KEY, person_id TEXT NOT NULL, gift TEXT NOT NULL, cost INTEGER NOT NULL, at TEXT NOT NULL, given_at TEXT)")
_lock = threading.Lock()


class AwardError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _pack(k: Any) -> Any:
    return k.registry.pack("awards", k.clock.today())


def _quarter(k: Any) -> str:
    year, month = k.clock.today().split("-")[:2]
    return f"{year} Q{(int(month) + 2) // 3}"


def _can_choose(k: Any, user: dict[str, Any]) -> bool:
    return bool(set(user["roles"]) & set(_pack(k).tables["choosers"]["roles"]))


def _name(k: Any, person_id: str) -> str:
    return k.sor.person(person_id)["display_name"]


def _check(k: Any, user: dict[str, Any], facts: dict[str, Any]) -> Any:
    ruled = k.pdp.evaluate("awards", facts, actor=f"human:{user['id']}")
    if not ruled.ok:
        raise AwardError(f"{ruled.error[0].upper()}{ruled.error[1:]} (rule {ruled.error_rule}).", 422)
    return ruled


def _record(k: Any, user: dict[str, Any], event: str, key: str, **payload: Any) -> None:
    try:
        record_own(k, user, event, payload, key)
    except NotRecorded as exc:
        raise AwardError(str(exc), 409) from None


def _mine(k: Any, person_id: str | None) -> dict[str, Any]:
    tables = _pack(k).tables
    if not person_id:
        return {"badges": [], "awards": [], "gifts": [], "balance": 0, "earned": 0, "used": 0}
    thanks = k.store.query("SELECT value, COUNT(*) AS n FROM feed_posts WHERE kind='thanks' AND removed=0 AND to_person=? GROUP BY value", (person_id,))
    won = k.store.query("SELECT quarter, award FROM award_nominations WHERE person_id=? AND won_at IS NOT NULL ORDER BY won_at DESC", (person_id,))
    gifts = k.store.query("SELECT * FROM award_gifts WHERE person_id=? ORDER BY at DESC", (person_id,))
    labels, levels = k.registry.pack("together", k.clock.today()).tables["values"], tables["badge_levels"]
    badges = [{"label": labels.get(t["value"], t["value"]), "count": t["n"], "level": max((lv for lv in levels if t["n"] >= levels[lv]), key=lambda lv: levels[lv])} for t in thanks]
    earned, used = sum(t["n"] for t in thanks) * tables["points"]["a_thanks"] + len(won) * tables["points"]["an_award"], sum(g["cost"] for g in gifts)
    return {"badges": sorted(badges, key=lambda b: -b["count"]), "awards": [{**w, "label": tables["awards"][w["award"]]} for w in won],
            "gifts": [{**g, "label": tables["gifts"][g["gift"]]} for g in gifts], "balance": max(earned - used, 0), "earned": earned, "used": used}


def _thanked(k: Any) -> dict[str, list[dict[str, Any]]]:
    """Who gave and who received the most thanks this quarter, and the latest ones. All of it is already on the company feed."""
    year, quarter = _quarter(k).split(" Q")
    first = f"{year}-{3 * int(quarter) - 2:02d}-01"
    rows = k.store.query("SELECT name, to_person, value, at FROM feed_posts WHERE kind='thanks' AND removed=0 AND at>=? ORDER BY at DESC, rowid DESC", (first,))
    labels = k.registry.pack("together", k.clock.today()).tables["values"]
    def most(names: list[str]) -> list[dict[str, Any]]:
        return [{"name": name, "count": n} for name, n in sorted(Counter(names).items(), key=lambda pair: (-pair[1], pair[0]))[:5]]
    return {"gave_most": most([r["name"] for r in rows]), "received_most": most([_name(k, r["to_person"]) for r in rows]),
            "activity": [{"by": r["name"], "to": _name(k, r["to_person"]), "for": labels.get(r["value"]), "at": r["at"]} for r in rows[:5]]}


def _ready(k: Any) -> None:
    together._ready(k)
    with k.store.tx() as conn:
        for statement in SCHEMA:
            conn.execute(statement)


def page(k: Any, user: dict[str, Any]) -> dict[str, Any]:
    _ready(k)
    tables, me, quarter = _pack(k).tables, org.person_for_user(k, user), _quarter(k)
    rows = k.store.query("SELECT * FROM award_nominations ORDER BY at DESC")
    won = {(r["quarter"], r["award"]) for r in rows if r["won_at"]}
    out = {"quarter": quarter, "awards": tables["awards"], "points": tables["points"], "gifts": [{"id": g, "label": label, "cost": tables["gift_points"][g]} for g, label in tables["gifts"].items()],
           "mine": _mine(k, me), **_thanked(k), "winners": [{"quarter": r["quarter"], "award": tables["awards"][r["award"]], "name": _name(k, r["person_id"]), "reason": r["reason"], "by": r["by_name"]} for r in rows if r["won_at"]],
           "people": sorted(({"id": p["id"], "name": p["display_name"]} for p in k.sor.people("employee") if p["id"] != me and p["attrs"].get("status") == "active"), key=lambda p: p["name"]),
           "sent": [{"award": tables["awards"][r["award"]], "name": _name(k, r["person_id"])} for r in rows if r["by_user"] == user["id"] and r["quarter"] == quarter], "can_choose": _can_choose(k, user)}
    if out["can_choose"]:
        # Nominations of the person looking are left out: they hear it when somebody else chooses.
        out["open"] = [{"id": r["id"], "award": tables["awards"][r["award"]], "name": _name(k, r["person_id"]), "reason": r["reason"], "by": r["by_name"], "yours": r["by_user"] == user["id"]}
                       for r in rows if r["quarter"] == quarter and (quarter, r["award"]) not in won and r["person_id"] != me]
        out["to_hand_over"] = [{"id": g["id"], "name": _name(k, g["person_id"]), "label": tables["gifts"][g["gift"]]} for g in k.store.query("SELECT * FROM award_gifts WHERE given_at IS NULL ORDER BY at")]
    return out


def nominate(k: Any, user: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    with _lock:
        _ready(k)
        person_id, award, reason, quarter = str(body.get("person_id") or ""), str(body.get("award") or ""), str(body.get("reason") or "").strip(), _quarter(k)
        person = k.sor.person(person_id)
        if not person or person["kind"] != "employee" or person["attrs"].get("status") != "active":
            raise AwardError("Choose a colleague.", 422)
        before = k.store.one("SELECT 1 AS x FROM award_nominations WHERE quarter=? AND award=? AND person_id=? AND by_user=?", (quarter, award, person_id, user["id"]))
        _check(k, user, {"award": award, "reason_length": len(reason), "is_self": person_id == org.person_for_user(k, user), "already_named": bool(before), "private_words": sounds_private(k, reason)})
        nomination = f"{quarter}:{award}:{person_id}:{user['id']}".replace(" ", "")
        _record(k, user, "award.nominated", f"award:nominated:{nomination}", award=award, quarter=quarter)
        with k.store.tx() as conn:
            conn.execute("INSERT INTO award_nominations (id, quarter, award, person_id, by_user, by_name, reason, at) VALUES (?,?,?,?,?,?,?,?)", (nomination, quarter, award, person_id, user["id"], user["name"], reason, k.clock.now_iso()))
    return page(k, user)


def choose(k: Any, user: dict[str, Any], nomination: str) -> dict[str, Any]:
    with _lock:
        _ready(k)
        row = k.store.one("SELECT * FROM award_nominations WHERE id=?", (nomination,))
        if not row:
            raise AwardError("That nomination is not here.", 404)
        if row["won_at"]:
            return page(k, user)
        taken = k.store.one("SELECT 1 AS x FROM award_nominations WHERE quarter=? AND award=? AND won_at IS NOT NULL", (row["quarter"], row["award"]))
        _check(k, user, {"can_choose": _can_choose(k, user), "chooser_is_nominee": row["person_id"] == org.person_for_user(k, user), "chooser_is_nominator": row["by_user"] == user["id"], "already_won": bool(taken)})
        _record(k, user, "award.chosen", f"award:chosen:{row['quarter']}:{row['award']}", award=row["award"], quarter=row["quarter"], winner=row["person_id"])
        with k.store.tx() as conn:
            conn.execute("UPDATE award_nominations SET won_at=?, chosen_by=? WHERE id=?", (k.clock.now_iso(), user["name"], nomination))
    return page(k, user)


def ask_for_gift(k: Any, user: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    me, gift, key = org.person_for_user(k, user), str(body.get("gift") or ""), str(body.get("idempotency_key") or "")
    if not me or not key:
        raise AwardError("Please try that again.", 422)
    with _lock:
        _ready(k)
        gift_id = f"{me}:{key}"
        if k.store.one("SELECT 1 AS x FROM award_gifts WHERE id=?", (gift_id,)):
            return page(k, user)
        cost = _check(k, user, {"gift": gift, "balance": _mine(k, me)["balance"]}).outputs["cost"]
        _record(k, user, "award.gift_asked", f"award:gift:{gift_id}", gift=gift, cost=cost)
        with k.store.tx() as conn:
            conn.execute("INSERT INTO award_gifts (id, person_id, gift, cost, at) VALUES (?,?,?,?,?)", (gift_id, me, gift, cost, k.clock.now_iso()))
    return page(k, user)


def handed_over(k: Any, user: dict[str, Any], gift_id: str) -> dict[str, Any]:
    with _lock:
        _ready(k)
        _check(k, user, {"can_choose": _can_choose(k, user)})
        if not k.store.one("SELECT 1 AS x FROM award_gifts WHERE id=?", (gift_id,)):
            raise AwardError("That gift is not on the list.", 404)
        _record(k, user, "award.gift_given", f"award:given:{gift_id}", gift=gift_id)
        with k.store.tx() as conn:
            conn.execute("UPDATE award_gifts SET given_at=? WHERE id=? AND given_at IS NULL", (k.clock.now_iso(), gift_id))
    return page(k, user)
