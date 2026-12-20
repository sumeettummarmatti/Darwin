"""Hours: ask to change a shift, plan overtime or send a week's timesheet, and see the team's week.

The rules are in policies/hours. Each request is a run of `hours_request`, where the person's own manager decides. The
request row is only the link to that run: what was approved is read from the recorded events, and attendance reads the
shift from there too.
"""
from __future__ import annotations

import threading
from datetime import date, timedelta
from typing import Any

from apps.api.routes._kernel_record import acting
from apps.api.routes import _attendance_service as attendance
from apps.api.routes._private_words import sounds_private
from apps.api.routes._work_calendar import holidays_off, is_working, leave_days
from core import org
from core.db import dumps, loads
from core.types import ProposedAction

SCHEMA = """CREATE TABLE IF NOT EXISTS hours_requests (id TEXT PRIMARY KEY, idem_key TEXT NOT NULL UNIQUE, person_id TEXT NOT NULL, kind TEXT NOT NULL,
            first_day TEXT NOT NULL, last_day TEXT NOT NULL, detail TEXT NOT NULL, run_id TEXT, at TEXT NOT NULL)"""
EVENTS = {"shift": "shift.changed", "overtime": "overtime.planned", "timesheet": "timesheet.approved", "day_off": "day_off.given"}
_lock = threading.Lock()


class HoursError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _pack(k: Any) -> Any:
    return k.registry.pack("hours", k.clock.today())


def _me(k: Any, user: dict[str, Any]) -> str:
    person_id = org.person_for_user(k, user)
    if not person_id:
        raise HoursError("Your sign-in has no employee record.", 404)
    return person_id


def _requests(k: Any, person_id: str) -> list[dict[str, Any]]:
    """Newest first, each with where it stands: waiting, approved or turned down."""
    with k.store.tx() as conn:
        conn.execute(SCHEMA)
    out = []
    for r in k.store.query("SELECT * FROM hours_requests WHERE person_id=? AND run_id IS NOT NULL ORDER BY at DESC, rowid DESC", (person_id,)):
        step = k.orchestrator.steps(r["run_id"]).get("approve") or {}
        state = {"done": "approved", "rejected": "turned_down"}.get(step.get("status"), "waiting")
        out.append({f: r[f] for f in ("id", "kind", "first_day", "last_day")} | {"detail": loads(r["detail"], {}), "state": state})
    return out


def _week_of(day: date) -> list[str]:
    monday = day - timedelta(days=day.weekday())
    return [(monday + timedelta(days=n)).isoformat() for n in range(7)]


def _team(k: Any, me: str) -> list[dict[str, Any]]:
    """The next seven days for each direct report: shift, leave, days off and planned overtime."""
    today, out, shifts = date.fromisoformat(k.clock.today()), [], attendance.pack(k).tables["shifts"]
    days = [(today + timedelta(days=n)).isoformat() for n in range(7)]
    for person_id in org.reports_of(k, me):
        person = k.sor.person(person_id)
        if person["attrs"].get("status") != "active":
            continue
        off, leave = holidays_off(k, person_id), leave_days(k, person_id)
        extra = {r["first_day"]: r["detail"]["minutes"] for r in _requests(k, person_id) if r["kind"] == "overtime" and r["state"] == "approved"}
        out.append({"person_id": person_id, "name": person["display_name"], "days": [
            {"day": d, "what": "leave" if d in leave else "off" if not is_working(k, date.fromisoformat(d), off) else "work",
             "shift": shifts[attendance.shift_of(k, person_id, d)]["label"].split(",")[0], "overtime": extra.get(d, 0)} for d in days]})
    return sorted(out, key=lambda p: p["name"])


def page(k: Any, user: dict[str, Any]) -> dict[str, Any]:
    me, tables, today = _me(k, user), _pack(k).tables, k.clock.today()
    mine = _requests(k, me)
    return {"policy": _pack(k).ref, "today": today, "shift": attendance.shift_of(k, me, today), "shifts": {s: v["label"] for s, v in attendance.pack(k).tables["shifts"].items()},
            "projects": tables["projects"], "week": _week_of(date.fromisoformat(today)), "requests": mine, "team": _team(k, me), "worked_off": _worked_off(k, me, mine),
            "overtime_left": tables["limits"]["overtime_a_month"] - _planned(mine, today[:7])}


def _planned(requests: list[dict[str, Any]], month: str) -> int:
    return sum(r["detail"]["minutes"] for r in requests if r["kind"] == "overtime" and r["state"] != "turned_down" and r["first_day"].startswith(month))


def _day(value: Any) -> date:
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        raise HoursError("Choose a date.", 422) from None


def _minutes(value: Any) -> int:
    try:
        return round(float(value or 0) * 60)
    except (TypeError, ValueError):
        raise HoursError("Give the hours as a number.", 422) from None


def ask(k: Any, user: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    me, kind, key = _me(k, user), str(body.get("kind") or ""), str(body.get("idempotency_key") or "")
    if not key:
        raise HoursError("Please try that again.", 422)
    today, name, reason = date.fromisoformat(k.clock.today()), k.sor.person(me)["display_name"], str(body.get("reason") or "").strip()[:200]
    first = last = _day(body.get("from"))
    facts: dict[str, Any] = {"kind": kind, "reason_length": len(reason), "private_words": sounds_private(k, reason)}
    detail: dict[str, Any] = {"reason": reason}
    if kind == "shift":
        last, shift, labels = _day(body.get("to")), str(body.get("shift") or ""), attendance.pack(k).tables["shifts"]
        facts |= {"shift": shift, "length_days": (last - first).days + 1, "same_shift": shift == attendance.shift_of(k, me, first.isoformat())}
        detail["shift"] = shift
        summary = f"Move {name} to the {labels.get(shift, {}).get('label')} shift from {first} to {last}? Reason: {reason}"
    elif kind == "overtime":
        minutes = _minutes(body.get("hours"))
        facts |= {"minutes": minutes}
        detail["minutes"] = minutes
        summary = f"Let {name} work {minutes / 60:g} extra hours on {first}? Reason: {reason}"
    elif kind == "day_off":
        worked = _day(body.get("worked_day")).isoformat()
        off, record = holidays_off(k, me), next((d for d in attendance.recent_days(k, me) if d["day"] == worked), {})
        facts |= {"worked_on_day_off": not is_working(k, date.fromisoformat(worked), off), "worked_minutes": record.get("worked_minutes") or 0,
                  "worked_days_ago": (today - date.fromisoformat(worked)).days, "wanted_is_working_day": is_working(k, first, off)}
        detail["worked_day"] = worked
        summary = f"Give {name} {first} off, for working {facts['worked_minutes'] / 60:.1f} hours on {worked}, a day off? Reason: {reason}"
    else:
        week = _week_of(first)
        first, last = date.fromisoformat(week[0]), date.fromisoformat(week[-1])
        lines = [{"day": d, "project": str(line.get("project") or ""), "minutes": _minutes(line.get("hours"))} for line in body.get("lines") or [] if (d := str(line.get("day"))) in week]
        lines = [line for line in lines if line["minutes"]]
        if any(line["minutes"] < 0 for line in lines):
            raise HoursError("Hours cannot be below zero.", 422)
        by_day = [sum(line["minutes"] for line in lines if line["day"] == d) for d in week]
        facts |= {"week_minutes": sum(by_day), "longest_day_minutes": max(by_day), "unknown_project": any(line["project"] not in _pack(k).tables["projects"] for line in lines)}
        detail["lines"] = lines
        summary = f"Approve {name}'s timesheet for the week of {first}: {sum(by_day) / 60:g} hours?"
    facts["starts_in_days"] = (first - today).days
    with _lock:
        mine = _requests(k, me)
        row = k.store.one("SELECT * FROM hours_requests WHERE idem_key=?", (f"{me}:{key}",))
        if row and row["run_id"]:
            return page(k, user)
        facts |= {"planned_this_month": _planned(mine, first.isoformat()[:7]),
                  "already_given": kind == "day_off" and any(r["detail"].get("worked_day") == detail["worked_day"] and r["state"] != "turned_down" for r in mine),
                  "overlap": any(r["kind"] == kind and r["state"] != "turned_down" and r["first_day"] <= last.isoformat() and first.isoformat() <= r["last_day"] for r in mine)}
        ruled = k.pdp.evaluate("hours", facts, actor=f"human:{user['id']}")
        if not ruled.ok:
            raise HoursError(f"{ruled.error[0].upper()}{ruled.error[1:]} (rule {ruled.error_rule}).", 422)
        if row is None:
            row = {"id": f"HRS-{k.store.one('SELECT COUNT(*) AS n FROM hours_requests')['n'] + 1001}"}
            with k.store.tx() as conn:
                conn.execute("INSERT INTO hours_requests VALUES (?,?,?,?,?,?,?,?,?)", (row["id"], f"{me}:{key}", me, kind, first.isoformat(), last.isoformat(), dumps(detail), None, k.clock.now_iso()))
        # A row without a run was never sent: the same key picks it up again here.
        run_id = k.orchestrator.start("hours_request", subject_id=me, principal=acting(k, user, me), inputs={
            "request_id": row["id"], "event": EVENTS[kind], "summary": summary, "facts": facts, "detail": {**detail, "from": first.isoformat(), "to": last.isoformat()}})
        with k.store.tx() as conn:
            conn.execute("UPDATE hours_requests SET run_id=? WHERE id=?", (run_id, row["id"]))
    return page(k, user)


def _worked_off(k: Any, me: str, mine: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Days off this person worked on and has not asked anything for yet."""
    off, asked = holidays_off(k, me), {r["detail"].get("worked_day") for r in mine if r["state"] != "turned_down"}
    return [{"day": d["day"], "minutes": d["worked_minutes"]} for d in attendance.recent_days(k, me)
            if d["worked_minutes"] and d["day"] not in asked and not is_working(k, date.fromisoformat(d["day"]), off)]


def plan_shifts(k: Any, user: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    """A manager sets the shift of their own people. The manager is the one who decides, so nobody else is asked."""
    me, key, shift = _me(k, user), str(body.get("idempotency_key") or ""), str(body.get("shift") or "")
    first, last, reason = _day(body.get("from")), _day(body.get("to")), str(body.get("reason") or "").strip()[:200]
    people = list(dict.fromkeys(str(p) for p in body.get("people") or []))
    if not key:
        raise HoursError("Please try that again.", 422)
    if not people:
        raise HoursError("Choose at least one person.", 422)
    if set(people) - set(org.reports_of(k, me)):
        raise HoursError("You can plan shifts only for people who report to you.", 403)
    ruled = k.pdp.evaluate("hours", {"kind": "shift", "shift": shift, "starts_in_days": (first - date.fromisoformat(k.clock.today())).days,
                                     "length_days": (last - first).days + 1, "reason_length": len(reason), "private_words": sounds_private(k, reason)}, actor=f"human:{user['id']}")
    if not ruled.ok:
        raise HoursError(f"{ruled.error[0].upper()}{ruled.error[1:]} (rule {ruled.error_rule}).", 422)
    for person_id in people:
        result = k.executor.submit(ProposedAction(
            action="hr.self.record_event", connector="hr.self", connector_action="record_event", subject_id=person_id,
            idem_key=f"shiftplan:{me}:{key}:{person_id}:v1", workflow="attendance",
            args={"person_id": person_id, "event": "shift.changed", "payload": {"request_id": f"PLAN-{key[:8]}", "approved_by": user["id"],
                  "detail": {"shift": shift, "from": first.isoformat(), "to": last.isoformat(), "reason": reason}}}),
            acting(k, user, person_id), k.sor.subject_view(person_id))
        if not result.done:
            raise HoursError(f"Not recorded: {result.reason}", result.status)
    return page(k, user)
