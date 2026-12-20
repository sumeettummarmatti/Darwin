"""Expenses: the rules judge every line, people decide, and nobody sees a receipt that is not their business."""

import base64
from datetime import date, timedelta

import pytest

from apps.api.routes import _expense_service as svc
from core.queue import QueueError
from tests.conftest import settle


def _user(kernel, user_id="USR-3310"):
    return next(u for u in kernel.users() if u["id"] == user_id)


def _day(kernel, ago=2):
    return (date.fromisoformat(kernel.clock.today()) - timedelta(days=ago)).isoformat()


def _receipt(kernel, text="one", user="USR-3310"):
    data = base64.b64encode(b"%PDF-1.4 " + text.encode()).decode()
    return svc.add_receipt(kernel, _user(kernel, user), {"name": "bill.pdf", "kind": "application/pdf", "data": data})["id"]


def _claim(kernel, *lines, key="k1", user="USR-3310", **more):
    svc.send_claim(kernel, _user(kernel, user), {"title": "Client visit", "idempotency_key": key, "lines": list(lines), **more})
    settle(kernel)
    return svc.claims(kernel, _user(kernel, user).get("person_id") or None)[0]


def _line(kernel, **changes):
    return {"category": "meals", "day": _day(kernel), "amount": 300, "merchant": "Canteen", **changes}


def _item(kernel, claim):
    return next(i for i in kernel.queue.list("open") if i["run_id"] == claim["run_id"])


def _approve(kernel, claim, user_id, decision="approve"):
    item = _item(kernel, claim)
    kernel.decide(item["id"], user_id, decision, context_hash=item["context_hash"])
    settle(kernel)


def test_a_small_claim_is_decided_by_the_manager_alone(kernel):
    claim = _claim(kernel, _line(kernel))
    with pytest.raises(QueueError):
        _approve(kernel, claim, "USR-102")                     # another manager
    _approve(kernel, claim, "USR-111")
    assert svc.claims(kernel, "EMP-3310")[0]["state"] == "approved"
    assert kernel.store.one("SELECT COUNT(*) AS n FROM lifecycle_events WHERE event='expense.approved' AND payload LIKE ?", (f"%{claim['id']}%",))["n"] == 1


def test_a_large_claim_also_needs_finance(kernel):
    claim = _claim(kernel, _line(kernel, category="flight", amount=26000, reason="booked late", receipt_id=_receipt(kernel)))
    _approve(kernel, claim, "USR-111")
    assert svc.claims(kernel, "EMP-3310")[0]["state"] == "waiting"
    _approve(kernel, claim, "USR-104")
    assert svc.claims(kernel, "EMP-3310")[0]["state"] == "approved"


def test_a_managers_own_claim_goes_to_their_manager(kernel):
    svc.send_claim(kernel, _user(kernel, "USR-111"), {"title": "Team lunch", "idempotency_key": "m", "lines": [_line(kernel)]})
    settle(kernel)
    claim = svc.claims(kernel, "EMP-2101")[0]
    with pytest.raises(QueueError):
        _approve(kernel, claim, "USR-111")
    _approve(kernel, claim, "USR-114")
    assert svc.claims(kernel, "EMP-2101")[0]["state"] == "approved"


@pytest.mark.parametrize("change, says", [({"amount": 900}, "attach a receipt"), ({"amount": 0}, "more than zero"), ({"ago": 61}, "within 60 days"),
                                          ({"ago": -2}, "after you have spent"), ({"category": "yacht"}, "listed kinds"), ({"amount": "lots"}, "a number"),
                                          ({"amount": float("nan")}, "sensible number"), ({"currency": "DOGE"}, "listed currencies")])
def test_lines_outside_the_rules_are_refused(kernel, change, says):
    if "ago" in change:
        change = {"day": _day(kernel, change["ago"])}
    with pytest.raises(svc.ExpenseError, match=f"(?i){says}"):
        _claim(kernel, _line(kernel, **change))


def test_the_same_spending_or_receipt_cannot_be_claimed_twice(kernel):
    _claim(kernel, _line(kernel, amount=900, receipt_id=_receipt(kernel)))
    with pytest.raises(svc.ExpenseError, match="claimed before"):
        _claim(kernel, _line(kernel, amount=900, receipt_id=_receipt(kernel)), key="k2")
    with pytest.raises(svc.ExpenseError, match="claimed before"):        # another line, the same bill
        _claim(kernel, _line(kernel, amount=700, receipt_id=_receipt(kernel)), key="k3")
    with pytest.raises(svc.ExpenseError, match="claimed before"):        # a colleague using the same bill
        _claim(kernel, _line(kernel, amount=700, receipt_id=_receipt(kernel, user="USR-2207")), key="k4", user="USR-2207")


def test_pressing_send_again_makes_one_claim(kernel):
    before = len(svc.claims(kernel))
    for _ in range(4):
        _claim(kernel, _line(kernel))
    assert len(svc.claims(kernel)) == before + 1


def test_a_trip_advance_comes_off_the_claim_once(kernel):
    trip = svc.trips(kernel, "EMP-3310")[0]                              # seeded: ₹10,000 in advance
    with pytest.raises(svc.ExpenseError, match="approved trips"):
        _claim(kernel, _line(kernel), trip_id=trip["id"])
    _approve(kernel, trip, "USR-111")
    first = _claim(kernel, _line(kernel, category="flight", amount=12000, receipt_id=_receipt(kernel)), trip_id=trip["id"])
    second = _claim(kernel, _line(kernel), trip_id=trip["id"], key="k2")
    assert first["advance"] == 10000 and second["advance"] == 0
    assert kernel.orchestrator.steps(first["run_id"])["total"]["outputs"]["to_pay"] == 2000


def test_receipts_are_private_to_the_people_involved(kernel):
    receipt_id = _receipt(kernel)
    _claim(kernel, _line(kernel, amount=900, receipt_id=receipt_id))
    for allowed in ("USR-3310", "USR-111", "USR-104"):                   # owner, the manager who decides, Finance
        assert svc.receipt(kernel, _user(kernel, allowed), receipt_id)[0] == "bill.pdf"
    for other in ("USR-2207", "USR-102", "USR-109"):
        with pytest.raises(svc.ExpenseError):
            svc.receipt(kernel, _user(kernel, other), receipt_id)
    assert svc.page(kernel, _user(kernel, "USR-2207"))["everyone"] is None


def test_a_file_that_is_not_what_it_claims_is_refused(kernel):
    with pytest.raises(svc.ExpenseError, match="not what its name says"):
        svc.add_receipt(kernel, _user(kernel), {"name": "a.png", "kind": "image/png", "data": base64.b64encode(b"<script>").decode()})


def test_the_ai_cannot_approve_a_claim(kernel):
    claim = _claim(kernel, _line(kernel))
    assert svc.ask_ai_to_approve(kernel, _user(kernel), claim["id"])["refused"]


def _trip(kernel, key="t1", **more):
    from datetime import date, timedelta
    day = lambda n: (date.fromisoformat(kernel.clock.today()) + timedelta(days=n)).isoformat()  # noqa: E731
    svc.ask_trip(kernel, _user(kernel), {"title": "Partner visits", "origin": "Bengaluru", "destination": "Delhi", "start": day(10), "end": day(12), "mode": "flight",
                                         "travel_class": "economy", "estimate": 124000, "advance": 0, "idempotency_key": key, **more})
    settle(kernel)
    trip = svc.page(kernel, _user(kernel))["trips"][0]
    return trip, next(i for i in kernel.queue.list("open") if i["run_id"] == trip["run_id"])["question"]


def test_the_manager_sees_every_city_the_hotel_and_who_is_going(kernel):
    trip, question = _trip(kernel, trip_kind="several", stops=["Pune", "Mumbai"], hotel_nights=2, **{"with": ["EMP-2207"]})
    assert "Bengaluru to Pune to Mumbai to Delhi," in question and "about ₹1,24,000?" in question
    assert "Hotel for 2 nights. With Tanvi Kulkarni." in question and trip["with"] == ["Tanvi Kulkarni"]


@pytest.mark.parametrize("change, says", [({"trip_kind": "several", "stops": [" "]}, "one to four stops"), ({"hotel_nights": 9}, "otel nights"), ({"with": ["EMP-0"]}, "from the list"), ({"trip_kind": "orbit"}, "hoose one way")])
def test_trips_outside_the_rules_are_refused(kernel, change, says):
    with pytest.raises(svc.ExpenseError, match=says):
        _trip(kernel, **change)


def test_a_shared_meal_counts_everyone_and_is_claimed_once(kernel):
    claim = _claim(kernel, _line(kernel, amount=2300, receipt_id=_receipt(kernel), **{"with": ["EMP-2207"]}))
    assert claim["lines"][0]["limit_inr"] == 3000 and claim["lines"][0]["with_names"] == ["Tanvi Kulkarni"]
    with pytest.raises(svc.ExpenseError, match="already claimed"):
        svc.check_line(kernel, _user(kernel, "USR-2207"), _line(kernel))
    assert svc.check_line(kernel, _user(kernel, "USR-2207"), _line(kernel, day=_day(kernel, 5)))["amount_inr"] == 300
    with pytest.raises(svc.ExpenseError, match="Only a meal"):
        svc.check_line(kernel, _user(kernel), _line(kernel, category="phone", **{"with": ["EMP-2207"]}))


def test_preferences_reach_the_travel_desk_and_not_the_manager(kernel):
    svc.save_preferences(kernel, _user(kernel), {"seat": "window", "meal": "vegetarian"})
    with pytest.raises(svc.ExpenseError, match="from the list"):
        svc.save_preferences(kernel, _user(kernel), {"seat": "wing"})
    start = (date.fromisoformat(kernel.clock.today()) + timedelta(days=9)).isoformat()
    svc.ask_trip(kernel, _user(kernel), {"title": "Workshop", "origin": "Bengaluru", "destination": "Pune", "start": start, "end": start,
                                         "mode": "flight", "travel_class": "economy", "estimate": 9000, "idempotency_key": "t1"})
    settle(kernel)
    manager = svc.page(kernel, _user(kernel, "USR-111"))
    assert manager["to_book"] is None and "window" not in str(manager["to_decide"])
    item = next(i for i in kernel.queue.list("open") if i.get("action") == "travel.approve")
    kernel.decide(item["id"], "USR-111", "approve", context_hash=item["context_hash"])
    settle(kernel)
    booked = svc.page(kernel, _user(kernel, "USR-112"))["to_book"]
    assert [t["preferences"]["seat"] for t in booked] == ["window"]
    assert svc.page(kernel, _user(kernel))["overview"]["trips"]["ahead"] == 1
