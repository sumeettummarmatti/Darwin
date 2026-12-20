"""A date the chat cannot read is asked about. It never quietly becomes tomorrow."""
from datetime import date

import pytest

from core import intents
from core.leave_text import read_leave

SUNDAY = date(2026, 12, 20)


def read(kernel, text):
    return read_leave(text, SUNDAY, kernel.registry.pack("chat_words", "2026-12-20").tables["words"])


@pytest.mark.parametrize("text, kind, days, start", [
    ("need leave tmrw", "casual", 1, "2026-12-21"), ("sick leave tdy", "sick", 1, "2026-12-20"),
    ("need leave on 24th", "casual", 1, "2026-12-24"), ("leave on 5th", "casual", 1, "2027-01-05"),
    ("apply leave 28/12", "casual", 1, "2026-12-28"), ("2 leaves from jan 4", "casual", 2, "2027-01-04"),
    ("need leave on thurs", "casual", 1, "2026-12-24"), ("I need leave next Monday and Tuesday", "casual", 2, "2026-12-21"),
    ("kal chutti chahiye", "casual", 1, "2026-12-21"), ("Book 9 days of earned leave from 2027-01-18", "earned", 9, "2027-01-18"),
])
def test_clear_requests_are_read_as_written(kernel, text, kind, days, start):
    assert read(kernel, text) == {"leave_type": kind, "days": days, "start_date": start, "clear": True}


@pytest.mark.parametrize("text", [
    "i need leave", "leave day after tomorrow", "parso chutti chahiye", "half day leave tomorrow", "leave from 4th to 6th jan",
    "leave on monday and thursday", "leave monday to wednesday", "leave for a week from monday", "leave on 31/02", "leave 24th or 26th",
    "leave today and tomorrow", "kal se 25 tak chutti", "leave on 2026-12-01",
])
def test_an_unclear_request_books_nothing_and_shows_what_was_understood(kernel, text):
    assert read(kernel, text)["clear"] is False
    before = kernel.store.one("SELECT COUNT(*) AS n FROM outbox")["n"]
    reply = intents.handle(kernel, "USR-3310", "I need leave: " + text)
    assert kernel.store.one("SELECT COUNT(*) AS n FROM outbox")["n"] == before and "run_id" not in reply
    assert reply["choices"][0]["say"].startswith("Book ")


def test_pressing_yes_books_exactly_what_was_shown(kernel):
    shown = intents.handle(kernel, "USR-3310", "i need leave")["choices"][0]
    booked = intents.handle(kernel, "USR-3310", shown["say"])
    assert booked["slots"] == {"leave_type": "casual", "days": 1, "start_date": "2026-12-21"}
