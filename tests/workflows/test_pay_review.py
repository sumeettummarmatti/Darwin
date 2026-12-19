"""Pay review: managers propose for their own reports inside a budget; the HR Head then Finance approve; payroll follows."""

import pytest

from apps.api.routes import _pay_review_service as svc
from apps.api.routes import _payroll_service as payroll
from core.queue import QueueError
from tests.conftest import settle


def _user(kernel, user_id="USR-111"):
    return next(u for u in kernel.users() if u["id"] == user_id)


def _one(kernel):
    return next(t for t in svc.page(kernel, _user(kernel))["team"] if t["eligible"])


def _send(kernel, **changes):
    person = _one(kernel)
    svc.send(kernel, _user(kernel), [{"person_id": person["person_id"], "raise_pct": person["high"], **changes}])
    settle(kernel)
    return person, svc.page(kernel, _user(kernel))["review"]


def _decide(kernel, review, user_id):
    item = next(i for i in kernel.queue.list("open") if i["run_id"] == review["run_id"])
    kernel.decide(item["id"], user_id, "approve", context_hash=item["context_hash"])
    settle(kernel)


def test_new_pay_starts_on_its_date_after_both_approve(kernel):
    person, review = _send(kernel)
    with pytest.raises(QueueError):
        _decide(kernel, review, "USR-104")                         # Finance cannot go before the HR Head
    _decide(kernel, review, "USR-103")
    assert payroll.basic_on(kernel, person["person_id"], "2099-01-01") == person["basic"]
    _decide(kernel, review, "USR-104")
    start = svc.page(kernel, _user(kernel))["cycle"]["from"]
    assert payroll.basic_on(kernel, person["person_id"], start) == review["lines"][0]["new_basic"]
    assert payroll.basic_on(kernel, person["person_id"], "2027-03-31") == person["basic"]


@pytest.mark.parametrize("change, says", [({"raise_pct": 24}, "say why"), ({"raise_pct": 40, "reason": "x"}, "25 percent"), ({"raise_pct": -1, "reason": "x"}, "never lowers"),
                                          ({"person_id": "EMP-4821"}, "report to you"), ({"person_id": "EMP-2101"}, "report to you"), ({"raise_pct": "lots"}, "number of percent")])
def test_raises_outside_the_rules_are_refused(kernel, change, says):
    with pytest.raises(svc.ReviewError, match=says):
        _send(kernel, **change)


def test_the_budget_holds(kernel):
    team = [t for t in svc.page(kernel, _user(kernel))["team"] if t["eligible"]]
    with pytest.raises(svc.ReviewError, match="more than the budget"):
        svc.send(kernel, _user(kernel), [{"person_id": t["person_id"], "raise_pct": 20, "reason": "everyone"} for t in team])


def test_sending_twice_keeps_one_review(kernel):
    _send(kernel)
    _send(kernel)
    assert sum(r["manager_id"] == "EMP-2101" for r in svc.reviews(kernel)) == 1


def test_people_do_not_see_pay_that_is_not_theirs_to_see(kernel):
    rahul = svc.page(kernel, _user(kernel, "USR-3310"))
    assert rahul["team"] == [] and rahul["everyone"] is None
    assert svc.page(kernel, _user(kernel, "USR-104"))["everyone"]
    assert svc.ask_ai(kernel, _user(kernel))["refused"]
