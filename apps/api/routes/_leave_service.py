"""Leave page: balances with the rule behind each figure, a check before sending, booking, cancelling, and the team's days.

* policies/leave still decides who may book what; this file only asks it, then starts the same `leave` workflow as chat.
* Days are counted by the server from the working calendar, never taken from the browser.
* People see their own leave. A manager sees dates for their own reports, never the reason or the leave type.
"""
from __future__ import annotations

import threading
from datetime import date, timedelta
from typing import Any

from apps.api.routes import _second_manager_service as second
from apps.api.routes._kernel_record import acting
from apps.api.routes._work_calendar import holidays, holidays_off, is_working, leave_bookings
from core import org
from core.types import ProposedAction

OPEN = ("booked", "waiting", "waiting_hr")
TEAM_DAYS = 21
_lock = threading.Lock()


class LeaveError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _pack(k: Any, name: str) -> Any:
    return k.registry.pack(name, k.clock.today())


def _person(k: Any, user: dict[str, Any]) -> str:
    person_id = org.person_for_user(k, user)
    if not person_id:
        raise LeaveError("Your sign-in has no employee record, so there is no leave to show.", 404)
    return person_id


def page(k: Any, user: dict[str, Any]) -> dict[str, Any]:
    person_id = _person(k, user)
    rules, today = _pack(k, "leave_page"), k.clock.today()
    balances = k.sor.person(person_id)["attrs"].get("leave_balance") or {}
    bookings = leave_bookings(k, person_id)
    chosen = holidays_off(k, person_id)
    types = []
    for leave_type, label in rules.tables["types"].items():
        have = float(balances.get(leave_type, 0))
        year = rules.evaluate({"leave_type": leave_type, "balance": have})
        state = _state_days(k, person_id, leave_type)
        mine = [b for b in bookings if b["leave_type"] == leave_type]
        types.append({"id": leave_type, "label": label, "available": have, "yearly": state.outputs.get("yearly_entitlement"),
                      "booked": sum(b["days"] for b in mine if b["state"] == "booked"),
                      "waiting": sum(b["days"] for b in mine if b["state"].startswith("waiting")),
                      "carries_over": year.outputs["carries_over"], "lapses": year.outputs["lapses"],
                      "terms": terms(k, person_id, leave_type, state.outputs.get("yearly_entitlement"), rules),
                      "rule_ids": state.rule_ids[-1:] + year.rule_ids, "packs": [state.pack_ref, rules.ref]})
    for b in bookings:
        b["can_cancel"] = b["state"] == "booked" and bool(b["dates"]) and _can_cancel(k, b)
    return {"person": k.sor.person(person_id)["display_name"], "state": org.state_of(k, person_id), "types": types,
            "parts": rules.tables["parts"], "bookings": bookings, "today": today,
            "year_end": rules.tables["year_end"],
            "holidays": [{**h, "mine": h["day"] in chosen} for h in holidays(k, person_id) if h["day"] >= today],
            "days_off": sorted(chosen), "weekly_off": _pack(k, "attendance").tables["weekly_off"]["days"],
            "team": team(k, person_id)}


def _state_days(k: Any, person_id: str, leave_type: str) -> Any:
    return _pack(k, "state_rules").evaluate({"state": org.state_of(k, person_id), "leave_type": leave_type})


def terms(k: Any, person_id: str, leave_type: str, yearly: Any, page_rules: Any) -> list[dict[str, str]]:
    """The rules of one leave type in plain words. Each line is found by asking the policy, so it changes when the policy does."""
    policy, longest = _pack(k, "leave"), int(yearly or 30)
    ask_for = lambda days, notice=1: policy.evaluate({"leave_type": leave_type, "days_requested": days, "balance": 366, "advance_days": notice}).outputs   # noqa: E731
    by_length = {n: ask_for(n) for n in range(1, longest + 1)}
    booked = [n for n, out in by_length.items() if out.get("auto_book")]
    paper = [n for n, out in by_length.items() if out.get("certificate_required")]
    year = page_rules.evaluate({"leave_type": leave_type, "balance": 366}).outputs
    words = lambda n: "1 day" if n == 1 else f"{n} days"   # noqa: E731
    lines = [{"ask": "How much do I get in a year?", "answer": f"{yearly:g} days, under the rules of your state." if yearly is not None else "Your state's rules do not set a number. Your balance is what you have."}]
    if not booked:
        lines.append({"ask": "Who decides?", "answer": "Your manager decides every request."})
    else:
        rest = "Any length you have the balance for is booked straight away." if max(booked) == longest else f"Up to {words(max(booked))} is booked straight away. Longer goes to your manager."
        lines.append({"ask": "Who decides?", "answer": rest})
        lines.append({"ask": "Can I take it today?", "answer": "Yes, with no notice." if ask_for(1, 0).get("auto_book") else "Your manager decides when there is no notice."})
    lines.append({"ask": "Do I need a certificate?", "answer": f"Yes, for {words(min(paper))} or more." if paper else "No."})
    lines.append({"ask": "What happens at the end of the year?", "answer": f"Up to {words(int(year['carries_over']))} carry over. The rest lapses." if year["carries_over"] else "Nothing carries over, so use it in the year."})
    return lines


def _can_cancel(k: Any, booking: dict[str, Any]) -> bool:
    ahead = (date.fromisoformat(booking["dates"][0]) - date.fromisoformat(k.clock.today())).days
    return bool(_pack(k, "leave_page").evaluate({"starts_in_days": ahead}).outputs["can_cancel"])


def check(k: Any, user: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    """What would happen, before anything is sent: the days counted, the balance after, and who decides."""
    person_id = _person(k, user)
    leave_type, part = str(body.get("leave_type") or ""), str(body.get("part") or "full")
    try:
        start, end = (date.fromisoformat(str(body.get(f) or "")) for f in ("start", "end"))
    except ValueError:
        raise LeaveError("Choose the first and the last day.", 422) from None
    if end < start:
        raise LeaveError("The last day is before the first day.", 422)
    longest = _pack(k, "leave_page").tables["limits"]["longest_days"]
    if (end - start).days > longest:
        raise LeaveError(f"Ask HR about leave longer than {longest} days.", 422)
    off = holidays_off(k, person_id)
    span = [start + timedelta(days=n) for n in range((end - start).days + 1)]
    working = [d.isoformat() for d in span if is_working(k, d, off)]
    overlap = any(set(working) & set(b["dates"]) and not (part != "full" and b["part"] not in ("full", part))
                  for b in leave_bookings(k, person_id) if b["state"] in OPEN)
    ruled = k.pdp.evaluate("leave_page", {"leave_type": leave_type, "part": part, "working_days": len(working), "overlap": overlap},
                           actor=f"human:{user['id']}")
    if not ruled.ok:
        raise LeaveError(f"{ruled.error[0].upper()}{ruled.error[1:]} (rule {ruled.error_rule}).", 409 if overlap else 422)
    days = ruled.outputs["days"]
    have = float((k.sor.person(person_id)["attrs"].get("leave_balance") or {}).get(leave_type, 0))
    decision = _pack(k, "leave").evaluate({
        "leave_type": leave_type, "days_requested": days, "balance": have,
        "advance_days": (date.fromisoformat(working[0]) - date.fromisoformat(k.clock.today())).days,
        "yearly_entitlement": _state_days(k, person_id, leave_type).outputs.get("yearly_entitlement")})
    manager = org.manager_of(k, person_id)
    away = {p for p in (org.reports_of(k, manager) if manager else []) if p != person_id
            for b in leave_bookings(k, p) if b["state"] == "booked" and set(b["dates"]) & set(working)}
    return {"days": days, "start": working[0], "skipped": len(span) - len(working), "available": have,
            "balance_after": have - days, "route": decision.outputs["route"], "reason": decision.outputs["reason"],
            "certificate_required": bool(decision.outputs.get("certificate_required")), "rule_ids": decision.rule_ids,
            "policy": decision.pack_ref, "teammates_away": len(away)}


def ask(k: Any, user: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    """Send it. The overlap rule makes a second press harmless: those days already have a request."""
    person_id = _person(k, user)
    with _lock:
        plan = check(k, user, body)
        part, leave_type = str(body.get("part") or "full"), str(body["leave_type"])
        run_id = k.orchestrator.start("leave", subject_id=person_id, principal=acting(k, user, person_id), inputs={
            "person_id": person_id, "leave_type": leave_type, "days": plan["days"], "start_date": plan["start"], "part": part,
            "note": str(body.get("note") or "").strip()[:300], "receipt": _receipt(k, person_id, leave_type, plan["start"], part)})
    state = next(b["state"] for b in leave_bookings(k, person_id) if b["run_id"] == run_id)
    return {"run_id": run_id, "state": state, "page": page(k, user)}


def _receipt(k: Any, person_id: str, leave_type: str, start: str, part: str) -> str:
    """The booking number's last part: v1 unless it is a half day, or the same leave was cancelled or turned down before."""
    again = sum(1 for b in leave_bookings(k, person_id)
                if b["leave_type"] == leave_type and b["part"] == part and b["dates"][:1] == [start])
    name = "v1" if part == "full" else part
    return f"{name}-again{again}" if again else name


def cancel(k: Any, user: dict[str, Any], run_id: str) -> dict[str, Any]:
    """Give back leave that has not begun. Both writes carry the booking's own key, so it can only be given back once."""
    person_id = _person(k, user)
    booking = next((b for b in leave_bookings(k, person_id) if b["run_id"] == run_id), None)
    if booking is None:
        raise LeaveError("That is not one of your bookings.", 404)
    if booking["state"] == "cancelled":
        return page(k, user)
    if booking["state"] != "booked" or not _can_cancel(k, booking):
        raise LeaveError("Only booked leave that has not started can be cancelled (rule LP-004). Ask HR about the rest.", 409)
    start = booking["dates"][0]
    _self_write(k, user, person_id, "record_leave", f"leave:cancel:{run_id}:days",
                {"person_id": person_id, "leave_type": booking["leave_type"], "days": -booking["days"], "start": start})
    _self_write(k, user, person_id, "record_event", f"leave:cancel:{run_id}:event",
                {"person_id": person_id, "event": "leave.cancelled", "payload": {"run_id": run_id, "start": start, "days": booking["days"]}})
    return page(k, user)


def choose_holiday(k: Any, user: dict[str, Any], day: str) -> dict[str, Any]:
    person_id, today = _person(k, user), k.clock.today()
    if day not in {h["day"] for h in holidays(k, person_id) if h["kind"] == "optional" and h["day"] > today}:
        raise LeaveError("That is not an optional holiday still ahead.", 422)
    chosen = holidays_off(k, person_id) - {h["day"] for h in holidays(k, person_id) if h["kind"] == "fixed"}
    if day not in chosen:
        ruled = k.pdp.evaluate("leave_page", {"optional_chosen": sum(d[:4] == day[:4] for d in chosen)}, actor=f"human:{user['id']}")
        if not ruled.ok:
            raise LeaveError(f"{ruled.error[0].upper()}{ruled.error[1:]} (rule {ruled.error_rule}).", 409)
        _self_write(k, user, person_id, "record_event", f"holiday:{person_id}:{day}:v1",
                    {"person_id": person_id, "event": "holiday.chosen", "payload": {"day": day}})
    return page(k, user)


def _self_write(k: Any, user: dict[str, Any], person_id: str, operation: str, key: str, args: dict[str, Any]) -> None:
    result = k.executor.submit(ProposedAction(action=f"hr.self.{operation}", connector="hr.self", connector_action=operation,
                                              subject_id=person_id, idem_key=key, workflow="leave", args=args),
                               acting(k, user, person_id), k.sor.subject_view(person_id))
    if not result.done:
        raise LeaveError(f"Not recorded: {result.reason}", result.status)


def team(k: Any, person_id: str) -> dict[str, Any]:
    """The next three weeks for this person's own reports: who is away on which day, and what is still undecided.
    People they guide as a second manager are listed too, dates only."""
    today = date.fromisoformat(k.clock.today())
    days = [today + timedelta(days=n) for n in range(TEAM_DAYS)]
    people = []
    own = org.reports_of(k, person_id)
    for report in own + [p for p in second.people(k, person_id) if p not in own]:
        off, marks = holidays_off(k, report), {}
        for b in leave_bookings(k, report):
            if b["state"] in OPEN:
                marks.update({d: "away" if b["state"] == "booked" else "asked" for d in b["dates"]})
        people.append({"person_id": report, "name": k.sor.person(report)["display_name"], "second": report not in own,
                       "days": [marks.get(d.isoformat()) or ("in" if is_working(k, d, off) else "off") for d in days]})
    return {"days": [d.isoformat() for d in days], "people": people}
