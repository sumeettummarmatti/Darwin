"""A person's job as it was on a past day, worked out by undoing the moves recorded since.

Every move is already kept with where the person was and where they went, so nothing extra is stored
and no past day can be edited.
"""
from __future__ import annotations

from datetime import date
from typing import Any

from core import org
from core.clock import COMPANY_ZONE, parse_ts


class PastRefused(Exception):
    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


def _day(at: str) -> str:
    """The company's calendar day: a move at 2 a.m. in Delhi is not the day before."""
    return parse_ts(at).astimezone(COMPANY_ZONE).date().isoformat()


def job_on(k: Any, person_id: str, day: str) -> dict[str, Any]:
    try:
        asked = date.fromisoformat(day).isoformat()
    except ValueError:
        raise PastRefused("Choose a date.") from None
    if asked > k.clock.today():
        raise PastRefused("Choose today or an earlier day.")
    joined = k.sor.person(person_id)["attrs"].get("date_of_joining")
    if joined and asked < joined:
        raise PastRefused("This person had not joined by then.", 404)

    place = dict(org.placement(k, person_id) or {})
    moves = [e for e in k.sor.events(person_id) if e["event"] in ("org.placed", "org.moved")]
    for e in reversed(moves):
        if _day(e["at"]) > asked and e["event"] == "org.moved":
            place.update({field: change["from"] for field, change in e["payload"]["moved"].items()})

    pos, dept, branch, entity = (org.position(k, place.get("position_id")), org.department(k, place.get("department_id")),
                                 org.branch(k, place.get("branch_id")), org.entity(k, place.get("entity_id")))
    manager = k.sor.person(place["manager_id"]) if place.get("manager_id") else None
    began = _day(moves[0]["at"]) if moves else None
    return {"day": asked,
            "job": {"title": (pos or {}).get("title"), "grade": (pos or {}).get("grade"), "department": (dept or {}).get("name"),
                    "branch": (branch or {}).get("name"), "entity": (entity or {}).get("name"), "manager": (manager or {}).get("display_name")},
            "moves_since": sum(_day(e["at"]) > asked for e in moves if e["event"] == "org.moved"),
            # Before our records begin, the earliest job we know is shown and said to be that.
            "records_begin": began if began and asked < began else None}
