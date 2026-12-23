"""Bonuses, arrears and loans: two people approve, payroll pays each once, a loan comes back in full, and amounts stay private."""
import pytest

from apps.api.routes import _pay_extras_service as svc
from apps.api.routes import _payroll_service as payroll
from tests.conftest import settle

RAHUL, PRIYA, POOJA, DEEPA, VIKRAM = "USR-3310", "USR-101", "USR-113", "USR-103", "USR-104"


def _user(kernel, user_id):
    return next(u for u in kernel.users() if u["id"] == user_id)


def _month(kernel):
    return kernel.clock.today()[:7]


def _ask(kernel, by=PRIYA, key="k", **body):
    svc.ask(kernel, _user(kernel, by), {"kind": "bonus", "person_id": "EMP-3310", "amount": 21234, "reason": "Kept the booking feed running", "idempotency_key": key, **body})
    settle(kernel)


def _approve(kernel, text, who=(DEEPA, VIKRAM), decision="approve"):
    for user_id in who:
        item = next(i for i in kernel.queue.list("open") if text in i["question"])
        kernel.decide(item["id"], user_id, decision, context_hash=item["context_hash"], note="Seen")
        settle(kernel)


def _line(kernel, month=None):
    return next(line for line in payroll.work_out(kernel, month or _month(kernel))[0] if line["person_id"] == "EMP-3310")


def _run(kernel):
    """Prepare and sign this month, then move to the next."""
    month = _month(kernel)
    payroll.prepare(kernel, _user(kernel, POOJA), month)
    settle(kernel)
    item = next(i for i in kernel.queue.list("open") if i["action"] == "payroll.sign_off" and month in str(i))
    kernel.decide(item["id"], VIKRAM, "approve", context_hash=item["context_hash"], note="Seen")
    settle(kernel)
    line = next(x for x in next(r for r in payroll.runs(kernel) if r["month"] == month)["lines"] if x["person_id"] == "EMP-3310")
    while _month(kernel) == month:
        kernel.clock.advance(86400)
    return line


def test_a_bonus_is_paid_once_and_only_after_both_approve(kernel):
    seq, before = kernel.store.one("SELECT MAX(seq) AS n FROM audit")["n"], _line(kernel)["net"]
    for _ in range(3):
        _ask(kernel)
    _approve(kernel, "bonus", (DEEPA,))
    assert _line(kernel)["bonus"] == 0
    _approve(kernel, "bonus", (VIKRAM,))
    assert _line(kernel)["bonus"] == 21234 and before < _line(kernel)["net"] <= before + 21234
    assert "21234" not in str(kernel.store.query("SELECT * FROM audit WHERE seq > ?", (seq,)))
    assert _run(kernel)["bonus"] == 21234 and _line(kernel)["bonus"] == 0


def test_a_loan_is_paid_out_and_comes_back_in_full(kernel):
    _ask(kernel, RAHUL, kind="loan", amount=10000, months=3)
    _approve(kernel, "loan")
    lines = [_run(kernel) for _ in range(5)]
    assert [line["loan_paid_out"] for line in lines] == [10000, 0, 0, 0, 0]
    assert [line["loan_due"] for line in lines] == [0, 3334, 3334, 3332, 0]
    assert svc.page(kernel, _user(kernel, RAHUL))["mine"][0]["left"] == 0


def test_the_instalments_shown_are_the_ones_payroll_takes(kernel):
    shown = lambda: svc.page(kernel, _user(kernel, RAHUL))["mine"][0]["instalments"]  # noqa: E731
    _ask(kernel, RAHUL, kind="loan", amount=10000, months=3)
    _approve(kernel, "loan")
    assert shown() == []                                                # nothing has been paid out yet
    _run(kernel)
    planned = shown()
    assert [(i["amount"], i["taken"]) for i in planned] == [(3334, False), (3334, False), (3332, False)]
    _run(kernel)
    assert shown() == [{**planned[0], "taken": True}, *planned[1:]]


def test_the_pay_run_check_counts_what_is_undecided(kernel):
    desk = lambda: payroll.office(kernel, _user(kernel, POOJA))["checks"]  # noqa: E731
    count = lambda c: next((w["count"] for w in c["waiting"] if w["label"].startswith("Bonuses")), 0)  # noqa: E731
    before = count(desk())
    _ask(kernel)
    assert count(desk()) == before + 1
    _approve(kernel, "bonus")
    after = desk()
    assert count(after) == before and {"label": "Bonuses", "people": 1, "amount": 21234} in after["changes"]


def test_turned_down_is_never_paid(kernel):
    _ask(kernel)
    _approve(kernel, "bonus", (DEEPA,), "reject")
    assert _line(kernel)["bonus"] == 0 and svc.page(kernel, _user(kernel, RAHUL))["mine"][0]["state"] == "turned_down"


@pytest.mark.parametrize("by, change, says", [("USR-111", {}, "only HR"), (PRIYA, {"person_id": "EMP-1101"}, "PX-G3|Choose"), (PRIYA, {"amount": 9999999}, "more than the limit"), (PRIYA, {"kind": "loan", "months": 3}, "their own loan"),
                                              (RAHUL, {"kind": "loan", "amount": 100, "months": 30}, "twelve months"), (PRIYA, {"month": "2020-01"}, "later month"), (PRIYA, {"reason": "ok"}, "say why"), (PRIYA, {"amount": "lots"}, "number")])
def test_requests_that_are_refused(kernel, by, change, says):
    with pytest.raises(payroll.PayrollError, match=f"(?i){says}"):
        _ask(kernel, by, **change)


def test_other_people_do_not_see_it(kernel):
    _ask(kernel)
    assert svc.page(kernel, _user(kernel, "USR-2207"))["all"] == [] and len(svc.page(kernel, _user(kernel, VIKRAM))["all"]) == 1


def test_a_resignation_in_chat_tells_finance_about_an_open_loan(kernel):
    from core.intents import handle

    _ask(kernel, RAHUL, kind="loan", amount=10000, months=3)
    _approve(kernel, "loan")
    _run(kernel)
    with_loan = handle(kernel, RAHUL, "I want to resign")["run_id"]
    without = handle(kernel, "USR-2207", "I want to resign")["run_id"]
    assert kernel.orchestrator.run(with_loan)["inputs"]["has_loan"] is True
    assert kernel.orchestrator.run(without)["inputs"]["has_loan"] is False
