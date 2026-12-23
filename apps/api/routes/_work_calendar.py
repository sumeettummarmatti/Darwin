"""Which days a person works: weekends, holidays in their country, optional holidays they chose, and their leave.

Shared by attendance, leave and payroll, so a day off is the same day off everywhere.
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from core import org
from core.db import loads
from core.intents import record_reader


def calendar_rules(k: Any) -> Any:
    return k.registry.pack("attendance", k.clock.today())


def holidays(k: Any, person_id: str) -> list[dict[str, Any]]:
    country = (org.entity_of(k, person_id) or {}).get("country") or "India"
    return [h for h in calendar_rules(k).tables["holidays"] if h.get("country", country) == country]


def chosen_holidays(k: Any, person_id: str) -> set[str]:
    rows = k.store.query("SELECT payload FROM lifecycle_events WHERE person_id=? AND event='holiday.chosen'", (person_id,))
    return {loads(r["payload"], {})["day"] for r in rows}


def holidays_off(k: Any, person_id: str) -> set[str]:
    """Holidays this person does not work: the fixed ones, and the optional ones they chose,
    and days given back for working on a day off."""
    given = {loads(r["payload"], {})["detail"]["from"] for r in k.store.query("SELECT payload FROM lifecycle_events WHERE person_id=? AND event='day_off.given'", (person_id,))}
    return {h["day"] for h in holidays(k, person_id) if h["kind"] == "fixed"} | chosen_holidays(k, person_id) | given


def is_working(k: Any, day: date, off: set[str]) -> bool:
    return day.weekday() not in calendar_rules(k).tables["weekly_off"]["days"] and day.isoformat() not in off


@record_reader("leave.calendar")
def _calendar_for_chat(k: Any, profile: dict[str, Any], text: str) -> dict[str, Any]:
    """Why a day needs no leave for this person, or None on a working day, so the chat and the leave page agree."""
    person_id = profile["person_id"]
    off, names = holidays_off(k, person_id), {h["day"]: h["name"] for h in holidays(k, person_id)}

    def why_off(day: date) -> str | None:
        return None if is_working(k, day, off) else names.get(day.isoformat(), "given back to you") if day.isoformat() in off else "weekend"
    return {"why_off": why_off}


def leave_bookings(k: Any, person_id: str) -> list[dict[str, Any]]:
    """Every leave request, newest first, with its state and the working days it covers."""
    cancelled = {loads(r["payload"], {}).get("run_id") for r in k.store.query(
        "SELECT payload FROM lifecycle_events WHERE person_id=? AND event='leave.cancelled'", (person_id,))}
    off = holidays_off(k, person_id)
    runs = k.store.query("SELECT id, inputs FROM workflow_runs WHERE workflow='leave' AND subject=? ORDER BY created_at DESC, id DESC", (person_id,))
    steps: dict[str, dict[str, str]] = {}
    for s in k.store.query("SELECT s.run_id, s.step_id, s.status FROM step_runs s JOIN workflow_runs r ON r.id=s.run_id "
                           "WHERE r.workflow='leave' AND r.subject=?", (person_id,)):
        steps.setdefault(s["run_id"], {})[s["step_id"]] = s["status"]
    out = []
    for run in runs:
        asked, done = loads(run["inputs"], {}), steps.get(run["id"], {})
        if run["id"] in cancelled:
            state = "cancelled"
        elif done.get("book_leave") == "done":
            state = "booked"
        elif "rejected" in (done.get("manager_approval"), done.get("policy_exception")):
            state = "turned_down"
        elif {"refused", "failed"} & set(done.values()):
            state = "stopped"
        else:
            state = "waiting_hr" if done.get("policy_exception") == "awaiting_human" else "waiting"
        out.append({"run_id": run["id"], "leave_type": asked.get("leave_type"), "days": float(asked.get("days") or 1),
                    "part": asked.get("part") or "full", "note": asked.get("note") or "", "state": state,
                    "dates": _covered(k, str(asked["start_date"])[:10], float(asked.get("days") or 1), off)})
    return out


def _covered(k: Any, start: str, days: float, off: set[str]) -> list[str]:
    """Leave is counted in working days, so a weekend or holiday in the middle is stepped over."""
    out: list[str] = []
    day = date.fromisoformat(start)
    for _ in range(400):
        if days <= 0:
            break
        if is_working(k, day, off):
            out.append(day.isoformat())
            days -= 1
        day += timedelta(days=1)
    return out


def leave_days(k: Any, person_id: str) -> set[str]:
    """Whole days of booked leave. A half day stays a working day, because the other half is worked."""
    return {d for b in leave_bookings(k, person_id) if b["state"] == "booked" and b["part"] == "full" for d in b["dates"]}
