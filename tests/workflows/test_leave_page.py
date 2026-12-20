"""Leave page: the server counts the days, the leave rules decide the route, and cancelling gives the days back once."""

from datetime import date, timedelta

import pytest

from apps.api.routes import _leave_service as svc
from apps.api.routes._work_calendar import leave_days
from tests.conftest import settle


def _user(kernel, user_id="USR-3310"):
    return next(u for u in kernel.users() if u["id"] == user_id)


def _monday(kernel, weeks=4):
    day = date.fromisoformat(kernel.clock.today()) + timedelta(days=7 * weeks)
    return day - timedelta(days=day.weekday())


def _ask(kernel, start, end=None, user="USR-3310", **more):
    body = {"leave_type": "casual", "start": start.isoformat(), "end": (end or start).isoformat(), **more}
    result = svc.ask(kernel, _user(kernel, user), body)
    settle(kernel)
    return result


def _left(kernel, person="EMP-3310", kind="casual"):
    return kernel.sor.person(person)["attrs"]["leave_balance"][kind]


def test_a_weekend_in_the_middle_is_not_counted(kernel):
    friday = _monday(kernel) + timedelta(days=4)
    plan = svc.check(kernel, _user(kernel), {"leave_type": "casual", "start": friday.isoformat(),
                                             "end": (friday + timedelta(days=3)).isoformat()})
    assert plan["days"] == 2 and plan["skipped"] == 2 and plan["route"] == "auto"


def test_booking_then_cancelling_gives_the_days_back_once(kernel):
    before = _left(kernel)
    run_id = _ask(kernel, _monday(kernel))["run_id"]
    assert _left(kernel) == before - 1
    for _ in range(3):
        svc.cancel(kernel, _user(kernel), run_id)
    assert _left(kernel) == before and leave_days(kernel, "EMP-3310") == set()
    _ask(kernel, _monday(kernel))                        # the same day can be booked again
    assert _left(kernel) == before - 1


def test_a_half_day_costs_half_and_the_other_half_is_still_free(kernel):
    before, day = _left(kernel), _monday(kernel)
    _ask(kernel, day, part="first_half")
    assert _left(kernel) == before - 0.5 and leave_days(kernel, "EMP-3310") == set()
    with pytest.raises(svc.LeaveError, match="already have leave"):
        _ask(kernel, day, part="first_half")
    _ask(kernel, day, part="second_half")
    assert _left(kernel) == before - 1


def test_long_leave_waits_for_the_manager_and_nothing_is_taken(kernel):
    before, day = _left(kernel, kind="earned"), _monday(kernel)
    result = _ask(kernel, day, day + timedelta(days=11), leave_type="earned")
    booking = svc.page(kernel, _user(kernel))["bookings"][0]
    assert booking["run_id"] == result["run_id"] and booking["state"] == "waiting" and _left(kernel, kind="earned") == before
    with pytest.raises(svc.LeaveError, match="LP-004"):
        svc.cancel(kernel, _user(kernel), result["run_id"])


@pytest.mark.parametrize("change, says", [({"leave_type": "gardening"}, "listed leave types"), ({"end": "2020-01-01"}, "before the first"),
                                          ({"part": "first_half", "days": 4}, "one day only")])
def test_requests_that_make_no_sense_are_refused(kernel, change, says):
    start = _monday(kernel)
    body = {"leave_type": "casual", "start": start.isoformat(), "end": (start + timedelta(days=change.pop("days", 0))).isoformat(), **change}
    with pytest.raises(svc.LeaveError, match=says):
        svc.check(kernel, _user(kernel), body)


def test_a_manager_and_the_it_lead_can_book_their_own_leave(kernel):
    for user_id in ("USR-111", "USR-109"):
        _ask(kernel, _monday(kernel), user=user_id)
        assert svc.page(kernel, _user(kernel, user_id))["bookings"][0]["state"] == "booked"


def test_a_manager_sees_dates_but_not_the_type_or_the_note(kernel):
    _ask(kernel, _monday(kernel, weeks=2), leave_type="sick", note="dentist")
    team = svc.page(kernel, _user(kernel, "USR-111"))["team"]
    rahul = next(p for p in team["people"] if p["person_id"] == "EMP-3310")
    assert "away" in rahul["days"] and "dentist" not in str(team) and "sick" not in str(team)
    assert "EMP-4821" not in {p["person_id"] for p in team["people"]}


def test_two_optional_holidays_at_most(kernel, monkeypatch):
    from apps.api.routes import _work_calendar as cal
    year = date.fromisoformat(kernel.clock.today()).year + 1
    days = [{"day": f"{year}-02-0{n}", "name": f"Optional {n}", "kind": "optional"} for n in (1, 2, 3)]
    monkeypatch.setattr(cal, "holidays", lambda k, p: days)
    monkeypatch.setattr(svc, "holidays", lambda k, p: days)
    for d in days[:2]:
        svc.choose_holiday(kernel, _user(kernel), d["day"])
    with pytest.raises(svc.LeaveError, match="already chosen two"):
        svc.choose_holiday(kernel, _user(kernel), days[2]["day"])


def test_the_rules_shown_for_a_leave_type_match_what_the_policy_does(kernel):
    from apps.api.routes import _leave_service
    shown = {t["id"]: {x["ask"]: x["answer"] for x in t["terms"]} for t in _leave_service.page(kernel, _user(kernel))["types"]}
    policy = kernel.registry.pack("leave", kernel.clock.today())
    books = lambda days: policy.evaluate({"leave_type": "casual", "days_requested": days, "balance": 99, "advance_days": 1}).outputs["auto_book"]   # noqa: E731
    assert "Up to 3 days" in shown["casual"]["Who decides?"] and books(3) and not books(4)
    assert shown["casual"]["Can I take it today?"].startswith("Your manager") and shown["sick"]["Can I take it today?"].startswith("Yes")
    assert "3 days or more" in shown["sick"]["Do I need a certificate?"] and shown["casual"]["Do I need a certificate?"] == "No."
    assert shown["casual"]["What happens at the end of the year?"].startswith("Nothing")


def test_chat_books_a_cancelled_day_again_but_never_twice(kernel):
    from core.intents import handle
    before, ask = _left(kernel), f"I need casual leave on {_monday(kernel)}"
    first = handle(kernel, "USR-3310", ask)
    assert first["run_id"] and _left(kernel) == before - 1
    assert "already have" in handle(kernel, "USR-3310", ask)["reply"] and _left(kernel) == before - 1

    svc.cancel(kernel, _user(kernel), first["run_id"])
    assert _left(kernel) == before
    second = handle(kernel, "USR-3310", ask)
    assert second["reply"].startswith("Done") and _left(kernel) == before - 1
    assert "already have" in handle(kernel, "USR-3310", ask)["reply"] and _left(kernel) == before - 1

    svc.cancel(kernel, _user(kernel), second["run_id"])
    _ask(kernel, _monday(kernel))                        # the page and chat share the booking numbers
    assert "already have" in handle(kernel, "USR-3310", ask)["reply"] and _left(kernel) == before - 1
