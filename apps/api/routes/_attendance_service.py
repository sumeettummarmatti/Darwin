"""Attendance: check in and out, the month, the team's day, and corrections.

* Every judgement (late, half day, overtime, how far back a correction may go) is made by policies/attendance.
* A day is read from the record's own events; there is no second copy to fall out of step.
* A correction is a workflow run decided by the person's manager (attendance.regularise, reserved).
* We keep the place a person chose, never their location.
"""
from __future__ import annotations

import threading
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from core import org
from core.db import loads
from core.types import Principal, ProposedAction

PACK, WORKFLOW = "attendance", "attendance_request"
SCHEMA = """CREATE TABLE IF NOT EXISTS attendance_requests (
    id TEXT PRIMARY KEY, idem_key TEXT NOT NULL UNIQUE, person_id TEXT NOT NULL, day TEXT NOT NULL, time_in TEXT NOT NULL,
    time_out TEXT NOT NULL, reason TEXT NOT NULL, run_id TEXT, created_at TEXT NOT NULL)"""
_lock = threading.Lock()


class AttendanceError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def pack(k: Any) -> Any:
    return k.registry.pack(PACK, k.clock.today())


def minutes(clock: str | None) -> int | None:
    if not clock:
        return None
    try:
        hours, mins = (int(p) for p in clock.split(":"))
    except ValueError:
        raise AttendanceError("Write the time as hours and minutes, like 09:30.", 422) from None
    if not (0 <= hours < 24 and 0 <= mins < 60):
        raise AttendanceError("That is not a time of day.", 422)
    return hours * 60 + mins


def _person(k: Any, user: dict[str, Any]) -> str:
    person_id = org.person_for_user(k, user)
    if not person_id:
        raise AttendanceError("Your sign-in has no employee record, so there is no attendance to show.", 404)
    return person_id


def shift_of(k: Any, person_id: str) -> str:
    table = pack(k).tables["department_shift"]
    department = org.department_of(k, person_id) or {}
    return table.get(department.get("id"), table["default"])


def holidays(k: Any, person_id: str) -> list[dict[str, Any]]:
    country = (org.entity_of(k, person_id) or {}).get("country") or "India"
    return [h for h in pack(k).tables["holidays"] if h.get("country", country) == country]


def local_now(k: Any, person_id: str) -> str:
    """The time now in the person's own office, as HH:MM."""
    zones = pack(k).tables["time_zone"]
    zone = zones.get((org.entity_of(k, person_id) or {}).get("country"), zones["default"])
    return datetime.fromisoformat(k.clock.now_iso()).astimezone(ZoneInfo(zone)).strftime("%H:%M")


def _recorded(k: Any, person_id: str) -> tuple[dict[str, dict[str, Any]], set[str]]:
    """Clock times per day, and the days covered by booked leave. Later events win."""
    days: dict[str, dict[str, Any]] = {}
    leave: set[str] = set()
    for row in k.store.query("SELECT event, payload FROM lifecycle_events WHERE person_id=? ORDER BY seq", (person_id,)):
        p = loads(row["payload"], {})
        if row["event"].startswith("attendance."):
            days.setdefault(p["day"], {}).update({f: p[f] for f in ("time_in", "time_out", "place") if p.get(f)})
            if row["event"] == "attendance.corrected":
                days[p["day"]]["corrected"] = True
    # Booked leave: the leave workflow's own runs whose booking step finished.
    booked = k.store.query("SELECT r.inputs FROM workflow_runs r JOIN step_runs s ON s.run_id=r.id WHERE r.workflow='leave' "
                           "AND r.subject=? AND s.step_id='book_leave' AND s.status='done'", (person_id,))
    off_days = pack(k).tables["weekly_off"]["days"]
    for row in booked:
        asked = loads(row["inputs"], {})
        day, left = date.fromisoformat(str(asked["start_date"])[:10]), float(asked.get("days") or 1)
        while left > 0:                              # leave is counted in working days
            if day.weekday() not in off_days:
                leave.add(day.isoformat())
                left -= 1
            day += timedelta(days=1)
    return days, leave


def _day_view(k: Any, rules: Any, shift: str, off: set[str], rec: dict[str, Any], day: str, leave: set[str]) -> dict[str, Any]:
    working = date.fromisoformat(day).weekday() not in rules.tables["weekly_off"]["days"] and day not in off
    decision = rules.evaluate({"shift": shift, "minutes_in": minutes(rec.get("time_in")), "minutes_out": minutes(rec.get("time_out")),
                               "working_day": working, "on_leave": day in leave})
    status = decision.outputs["status"]
    if day == k.clock.today() and status in ("absent", "incomplete"):
        status = "checked_in" if rec.get("time_in") else "not_yet"       # today is not over
    out = {**decision.outputs, "status": status}
    if status in ("checked_in", "not_yet"):
        out["unpaid_days"] = 0
    return {"day": day, **rec, **out, "rule_ids": decision.rule_ids}


def month(k: Any, user: dict[str, Any]) -> dict[str, Any]:
    person_id = _person(k, user)
    rules, shift, today = pack(k), shift_of(k, person_id), date.fromisoformat(k.clock.today())
    hols = holidays(k, person_id)
    off = {h["day"] for h in hols if h["kind"] == "fixed"}
    recorded, leave = _recorded(k, person_id)
    first = min([date.fromisoformat(d) for d in recorded] or [today])
    start = max(first, today - timedelta(days=29))
    days = [_day_view(k, rules, shift, off, recorded.get(d, {}), d, leave)
            for d in ((today - timedelta(days=n)).isoformat() for n in range((today - start).days + 1))]
    worked = [d["worked_minutes"] for d in days if d["worked_minutes"]]
    domains = k.registry.pack("rbac", k.clock.today()).tables["role_domains"]
    return {"may_record": any("hr_record" in domains.get(r, []) for r in user["roles"]),
            "person": k.sor.person(person_id)["display_name"], "today": days[0], "days": days, "policy": rules.ref,
            "shift": rules.tables["shifts"][shift]["label"], "places": rules.tables["places"], "reasons": rules.tables["reasons"],
            "correct_within_days": rules.tables["limits"]["correct_within_days"],
            "totals": {"present": sum(d["status"] == "present" for d in days), "unpaid_days": sum(d["unpaid_days"] for d in days),
                       "late": sum(d["late_minutes"] > 0 for d in days), "overtime_minutes": sum(d["overtime_minutes"] for d in days),
                       "average_minutes": round(sum(worked) / len(worked)) if worked else 0},
            "holidays": [h for h in hols if h["day"] >= k.clock.today()], "requests": requests(k, person_id)}


def clock(k: Any, user: dict[str, Any], direction: str, place: str) -> dict[str, Any]:
    """Check in or out. The key is the person and the day, so pressing twice records it once."""
    if direction not in ("in", "out"):
        raise AttendanceError("Choose check in or check out.", 422)
    if direction == "in" and place not in pack(k).tables["places"]:
        raise AttendanceError("Choose where you are working from.", 422)
    person_id, today = _person(k, user), k.clock.today()
    so_far = _recorded(k, person_id)[0].get(today, {})
    if direction == "out" and not so_far.get("time_in"):
        raise AttendanceError("You have not checked in today.", 409)
    if not so_far.get(f"time_{direction}"):
        payload = {"day": today, f"time_{direction}": local_now(k, person_id), **({"place": place} if direction == "in" else {})}
        result = k.executor.submit(ProposedAction(
            action="hr.record.record_event", connector="hr.record", connector_action="record_event", subject_id=person_id,
            idem_key=f"attendance:{person_id}:{today}:{direction}:v1", workflow="attendance",
            args={"person_id": person_id, "event": f"attendance.{direction}", "payload": payload}),
            k.principal(user["id"]), k.sor.subject_view(person_id))
        if not result.done:
            raise AttendanceError(f"Not recorded: {result.reason}", result.status)
    return month(k, user)


def requests(k: Any, person_id: str) -> list[dict[str, Any]]:
    with k.store.tx() as conn:
        conn.execute(SCHEMA)
    out = []
    for r in k.store.query("SELECT * FROM attendance_requests WHERE person_id=? ORDER BY created_at DESC, id DESC", (person_id,)):
        step = (k.orchestrator.steps(r["run_id"]) if r["run_id"] else {}).get("approve") or {}
        state = {"done": "approved", "rejected": "turned_down"}.get(step.get("status"), "waiting")
        out.append({f: r[f] for f in ("id", "day", "time_in", "time_out", "reason")} | {"state": state})
    return out


def ask(k: Any, user: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    """Ask for a correction. The same key is the same request, however often it is sent."""
    person_id, rules = _person(k, user), pack(k)
    day, time_in, time_out = (str(body.get(f) or "") for f in ("day", "time_in", "time_out"))
    reason, key = str(body.get("reason") or ""), str(body.get("idempotency_key") or "")
    if not key:
        raise AttendanceError("The form did not send its key. Reload the page and try again.", 422)
    try:
        days_ago = (date.fromisoformat(k.clock.today()) - date.fromisoformat(day)).days
    except ValueError:
        raise AttendanceError("Choose the day to correct.", 422) from None
    first, last = minutes(time_in), minutes(time_out)
    if first is None or last is None:
        raise AttendanceError("Give both the start and the end time.", 422)
    if reason not in rules.tables["reasons"]:
        raise AttendanceError("Choose one of the listed reasons (rule AT-G3).", 422)
    shift = shift_of(k, person_id)
    check = k.pdp.evaluate(PACK, {"days_ago": days_ago, "reason": reason, "minutes_in": first, "minutes_out": last, "shift": shift},
                           actor=f"human:{user['id']}")
    if not check.ok:
        raise AttendanceError(f"{check.error} (rule {check.error_rule}).", 422)
    with _lock:
        requests(k, person_id)
        row = k.store.one("SELECT * FROM attendance_requests WHERE idem_key=?", (f"{person_id}:{key}",))
        if row is None:
            number = k.store.one("SELECT COUNT(*) AS n FROM attendance_requests")["n"] + 1001
            row = {"id": f"ATT-{number}", "run_id": None}
            with k.store.tx() as conn:
                conn.execute("INSERT INTO attendance_requests VALUES (?,?,?,?,?,?,?,?,?)",
                             (row["id"], f"{person_id}:{key}", person_id, day, time_in, time_out, reason, None, k.clock.now_iso()))
        if row["run_id"] is None:
            run_id = k.orchestrator.start(WORKFLOW, subject_id=person_id, principal=k.principal(user["id"]), inputs={
                "request_id": row["id"], "day": day, "time_in": time_in, "time_out": time_out, "minutes_in": first, "minutes_out": last,
                "shift": shift, "place": body.get("place") or "office", "reason": reason,
                "reason_label": rules.tables["reasons"][reason], "note": str(body.get("note") or "")[:300]})
            with k.store.tx() as conn:
                conn.execute("UPDATE attendance_requests SET run_id=? WHERE id=?", (run_id, row["id"]))
    return month(k, user)


def team(k: Any, user: dict[str, Any]) -> list[dict[str, Any]]:
    """Today, for the people who report to this person. Nobody else's attendance is ever returned."""
    rules, today, out = pack(k), k.clock.today(), []
    for person_id in org.reports_of(k, _person(k, user)):
        recorded, leave = _recorded(k, person_id)
        off = {h["day"] for h in holidays(k, person_id) if h["kind"] == "fixed"}
        view = _day_view(k, rules, shift_of(k, person_id), off, recorded.get(today, {}), today, leave)
        out.append({"person_id": person_id, "name": k.sor.person(person_id)["display_name"], **view})
    return out


def ask_ai_to_approve(k: Any, user: dict[str, Any], request_id: str) -> dict[str, Any]:
    agent = Principal(id="agent:attendance_request@v1", kind="agent", name="attendance agent", on_behalf_of=k.principal(user["id"]))
    result = k.executor.submit(ProposedAction(action="attendance.regularise", args={"request": request_id}, workflow=WORKFLOW,
                                              idem_key=f"ai-approve:{request_id}"), agent, None)
    return {"refused": result.outcome == "refused", "reason": result.reason}
