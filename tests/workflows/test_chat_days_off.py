"""The chat counts leave on the same calendar as the leave page: nobody spends leave on a day they already have off."""
import pytest

import apps.api.routes.leave  # noqa: F401  (registers the calendar, as the server does)
from apps.api.routes import _teams_service as teams
from core import intents

ASK = "I need casual leave on "


def booked(kernel):
    return kernel.store.one("SELECT COUNT(*) AS n FROM workflow_runs")["n"]


@pytest.mark.parametrize("day, why", [("25 December", "Christmas"), ("26 December", "weekend")])
def test_one_day_that_is_already_off_books_nothing_and_says_why(kernel, day, why):
    before = booked(kernel)
    reply = intents.handle(kernel, "USR-3310", ASK + day)
    assert why in reply["reply"] and not reply.get("choices") and booked(kernel) == before


def test_several_days_starting_on_a_day_off_are_offered_from_the_next_working_day(kernel):
    before = booked(kernel)
    reply = intents.handle(kernel, "USR-3310", "I need 2 days casual leave from 25 December")
    assert [c["say"] for c in reply["choices"]] == ["Book 2 days of casual leave from 2026-12-28"] and booked(kernel) == before


def test_a_holiday_inside_a_range_is_not_counted(kernel):
    reply = intents.handle(kernel, "USR-3310", "I need casual leave from 24 December to 28 December")
    assert [c["say"] for c in reply["choices"]] == ["Book 2 days of casual leave from 2026-12-24"]


def test_a_working_day_is_still_booked_at_once(kernel):
    reply = intents.handle(kernel, "USR-3310", ASK + "24 December")
    assert "2026-12-24" in reply["reply"] and reply.get("run_id")


def test_teams_opens_a_leave_form_only_for_a_working_day(kernel):
    user = {"id": "USR-3310", "person_id": "EMP-3310", "label": "human:USR-3310"}
    assert teams.card_to_open(kernel, user, ASK + "25 December") is None
    assert teams.card_to_open(kernel, user, ASK + "24 December")["values"]["start"] == "2026-12-24"
