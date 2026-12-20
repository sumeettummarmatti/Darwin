"""Chat and Teams answers from the everyday pages: pay, claims, tickets, journeys, time and thanks.

Like `chat_answers.py`: one reader for each intent, using the page's own service, no model, nothing changed.
A chat can be read over a shoulder or sit in a Teams history, so no reply here contains a pay figure, the words of a
ticket, or the name of a private journey.
"""
from __future__ import annotations

from datetime import date
from typing import Any

from apps.api.routes import _attendance_service as attendance
from apps.api.routes import _expense_service as expenses
from apps.api.routes import _journey_service as journeys
from apps.api.routes import _payroll_service as payroll
from apps.api.routes import _ticket_service as tickets
from apps.api.routes import _together_service as together
from core import org
from core.intents import record_reader

CLAIM_STATE = {"waiting": "waiting for a decision", "approved": "approved, to be paid with your salary", "paid": "paid",
               "turned_down": "turned down", "stopped": "stopped; HR can see why"}
NO_RECORD = {"reply": "Your sign-in has no employee record, so there is nothing of yours to show here."}


def _source(clause: str, pack: str) -> list[dict[str, str]]:
    return [{"clause": clause, "pack": pack}]


def _day(value: str) -> str:
    day = date.fromisoformat(value[:10])
    return f"{day.day} {day:%B}"


@record_reader("pay.mine")
def pay(k: Any, profile: dict[str, Any], text: str) -> dict[str, Any]:
    if not org.person_for_user(k, profile):
        return NO_RECORD
    mine = payroll.mine(k, profile)
    slip = f"Your latest payslip is for {date.fromisoformat(mine['slips'][0]['month'][:7] + '-01'):%B %Y}." if mine["slips"] else "You have no payslip yet."
    return {"reply": f"{slip} I don't show amounts in chat. The Pay page has your payslips and your tax choice.", "citations": _source("Your payslips", mine["policy"])}


@record_reader("expenses.mine")
def claims(k: Any, profile: dict[str, Any], text: str) -> dict[str, Any]:
    person_id = org.person_for_user(k, profile)
    if not person_id:
        return NO_RECORD
    mine = expenses.claims(k, person_id)[:3]
    said = " ".join(f"“{c['title']}” ({c['id']}) is {CLAIM_STATE.get(c['state'], c['state'])}." for c in mine)
    return {"reply": said or "You have not claimed anything yet. The Expenses page is where you start.", "citations": _source("Your claims", expenses._pack(k).ref)}


@record_reader("tickets.mine")
def my_tickets(k: Any, profile: dict[str, Any], text: str) -> dict[str, Any]:
    page, draft = tickets.page(k, profile), tickets.draft(k, text)
    if draft:
        return {"reply": "This looks like one for the Helpdesk. Nothing has been sent yet: check it and send it in HR Autopilot.", "draft_ticket": draft,
                "citations": _source("Helpdesk topics", page["policy"])}
    live = [t for t in page["mine"] if t["state"] != "closed"]
    said = " ".join(f"{t['id']} is with {t['taken_by'] or 'the team'}." for t in live[:3]) if live else "You have no open tickets."
    return {"reply": f"{said} To ask for help with something new, open the Helpdesk and choose what it is about.", "citations": _source("Your tickets", page["policy"])}


@record_reader("journeys.mine")
def my_journeys(k: Any, profile: dict[str, Any], text: str) -> dict[str, Any]:
    page = journeys.page(k, profile)
    live = [j for j in page["mine"] if j["state"] in ("on_track", "late")]
    said = []
    for j in live:
        step = next(t for t in j["tasks"] if not t["done_at"])
        said.append("You are on a private journey. Open it to see what is next." if j["private"] else f"On “{j['label']}”, next is: {step['title']}, by {_day(step['due'])}.")
    return {"reply": " ".join(said) or "You are not on a journey. You can start one yourself.", "citations": _source("Your journeys", page["policy"])}


@record_reader("attendance.mine")
def my_time(k: Any, profile: dict[str, Any], text: str) -> dict[str, Any]:
    if not org.person_for_user(k, profile):
        return NO_RECORD
    month = attendance.month(k, profile)
    today = month["today"]
    said = f"You checked in at {today['time_in']}" + (f" and out at {today['time_out']}." if today.get("time_out") else ".") if today.get("time_in") else "You have not checked in today."
    return {"reply": f"{said} You can check in, or fix a missed day, on My time.", "citations": _source("Your attendance", month["policy"])}


@record_reader("together.thanks")
def thanks(k: Any, profile: dict[str, Any], text: str) -> dict[str, Any]:
    page = together.page(k, profile)
    left = page["thanks_left"]
    return {"reply": f"You can thank {left} more {'person' if left == 1 else 'people'} this month. Choose who and what for on Together." if left
            else "You have given all your thanks for this month. You can still comment on a post.", "citations": _source("Limit on thanks", page["policy"])}
