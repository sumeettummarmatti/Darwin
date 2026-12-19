"""Chat and Teams answers for the everyday pages, and complaints that come before anything else."""

import pytest

from apps.api.routes import _private_words, _together_service, _ticket_service
from apps.api.routes import chat_answers_daily  # noqa: F401  registers the readers
from core import intents


def _user(kernel, user_id="USR-3310"):
    return next(u for u in kernel.users() if u["id"] == user_id)


@pytest.mark.parametrize("text, has, route", [
    ("show my payslip", "latest payslip is for", "pay"), ("has my claim been approved?", "EXP-", "expenses"), ("my laptop is broken", "Helpdesk", "tickets"),
    ("what is next on my journey", "Starting a new role", "journeys"), ("did I check in today", "My time", "attendance"), ("I want to thank a colleague", "this month", "together")])
def test_each_page_answers_from_its_own_record(kernel, text, has, route):
    answer = intents.handle(kernel, "USR-3310", text)
    assert has in answer["reply"] and answer["link"]["route"] == f"#/{route}" and answer["tier"] == 0 and answer["citations"]


def test_no_pay_figure_or_private_journey_in_chat(kernel):
    assert "₹" not in intents.handle(kernel, "USR-3310", "show my payslip")["reply"]
    reply = intents.handle(kernel, "USR-2207", "what is next on my journey")["reply"]
    assert "private" in reply and "break" not in reply


def test_a_complaint_is_private_even_when_it_mentions_resigning(kernel):
    text = "I was harassed by my manager and I want to resign"
    runs = kernel.store.one("SELECT COUNT(*) AS n FROM workflow_runs WHERE workflow='exit'")["n"]
    assert _private_words.sounds_private(kernel, text)
    intents.handle(kernel, "USR-3310", text)
    assert kernel.store.one("SELECT COUNT(*) AS n FROM workflow_runs WHERE workflow='exit'")["n"] == runs
    with pytest.raises(_ticket_service.TicketError):
        _ticket_service.open_ticket(kernel, _user(kernel), {"topic": "other", "title": "Help", "text": text, "idempotency_key": "a"})
    with pytest.raises(_together_service.TogetherError):
        _together_service.post(kernel, _user(kernel), {"kind": "post", "text": text, "idempotency_key": "a"})


def test_checking_in_changes_the_answer(kernel):
    from apps.api.routes import _attendance_service as attendance

    user = _user(kernel, "USR-109")
    if not attendance.month(kernel, user)["today"].get("time_in"):
        assert "have not checked in" in intents.handle(kernel, "USR-109", "did I check in today")["reply"]
        attendance.clock(kernel, user, "in", next(iter(attendance.pack(kernel).tables["places"])))
    assert "You checked in at" in intents.handle(kernel, "USR-109", "did I check in today")["reply"]
