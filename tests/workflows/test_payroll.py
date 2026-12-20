"""Payroll: rules work out every line, HR prepares, only Finance signs, and people see their own payslip alone."""

import pytest

from apps.api.routes import _expense_service as expenses
from apps.api.routes import _payroll_service as svc
from core.queue import QueueError
from tests.conftest import settle


def _user(kernel, user_id):
    return next(u for u in kernel.users() if u["id"] == user_id)


def _prepare(kernel):
    month = kernel.clock.today()[:7]
    svc.prepare(kernel, _user(kernel, "USR-113"), month)
    settle(kernel)
    return month, next(r for r in svc.runs(kernel) if r["month"] == month)


def _sign(kernel, run, user_id="USR-104", decision="approve"):
    item = next(i for i in kernel.queue.list("open") if i["run_id"] == run["run_id"])
    kernel.decide(item["id"], user_id, decision, context_hash=item["context_hash"])
    settle(kernel)


def test_payslips_appear_only_after_finance_signs(kernel):
    rahul = _user(kernel, "USR-3310")
    before = len(svc.mine(kernel, rahul)["slips"])
    month, run = _prepare(kernel)
    assert len(svc.mine(kernel, rahul)["slips"]) == before
    with pytest.raises(QueueError):
        _sign(kernel, run, "USR-113")                                    # the person who prepared it
    _sign(kernel, run)
    slips = svc.mine(kernel, rahul)["slips"]
    assert len(slips) == before + 1 and slips[0]["month"] == month and {s["person_id"] for s in slips} == {"EMP-3310"}


def test_preparing_twice_makes_one_run_and_a_rejected_one_can_be_redone(kernel):
    for _ in range(3):
        month, run = _prepare(kernel)
    assert len([r for r in svc.runs(kernel) if r["month"] == month]) == 1
    _sign(kernel, run, decision="reject")
    _prepare(kernel)
    assert [r["state"] for r in svc.runs(kernel) if r["month"] == month] == ["waiting", "turned_down"]


def test_an_approved_expense_is_paid_once_with_salary(kernel):
    claim = next(c for c in expenses.claims(kernel, "EMP-3310"))
    item = next(i for i in kernel.queue.list("open") if i["run_id"] == claim["run_id"])
    kernel.decide(item["id"], "USR-111", "approve", context_hash=item["context_hash"])
    settle(kernel)
    _month, run = _prepare(kernel)
    line = next(li for li in run["lines"] if li["person_id"] == "EMP-3310")
    assert line["expenses"] == claim["amount"] and claim["id"] in line["expense_ids"]
    _sign(kernel, run)
    assert next(c for c in expenses.claims(kernel, "EMP-3310") if c["id"] == claim["id"])["state"] == "paid"
    lines, _ = svc.work_out(kernel, "2099-01")
    assert claim["id"] not in str(lines)


def test_one_missing_salary_stops_the_whole_run(kernel):
    kernel.sor.update_attrs("EMP-3310", {"basic_monthly": None}, "test", "fixture")
    with pytest.raises(svc.PayrollError, match="PR-G6"):
        _prepare(kernel)
    assert svc.office(kernel, _user(kernel, "USR-104"))["blocked"][0]["person_id"] == "EMP-3310"


def test_only_the_payroll_desk_sees_the_run(kernel):
    for user_id in ("USR-3310", "USR-111", "USR-109"):
        with pytest.raises(svc.PayrollError):
            svc.office(kernel, _user(kernel, user_id))
    with pytest.raises(svc.PayrollError):
        svc.prepare(kernel, _user(kernel, "USR-104"), kernel.clock.today()[:7])      # Finance signs, so it cannot prepare


def test_a_tax_choice_changes_the_tax_and_bad_ones_are_refused(kernel):
    rahul = _user(kernel, "USR-3310")
    chosen = svc.declare(kernel, rahul, {"regime": "old", "savings": 150000, "rent": 100000})
    assert chosen["declared"]["regime"] == "old" and chosen["compare"]["old"]["deductions"] == 250000
    for body, says in (({"regime": "magic"}, "new or the old"), ({"regime": "old", "savings": -5}, "sensible")):
        with pytest.raises(svc.PayrollError, match=says):
            svc.declare(kernel, rahul, body)


def test_the_ai_cannot_sign_off_pay(kernel):
    assert svc.ask_ai_to_sign(kernel, _user(kernel, "USR-113"), kernel.clock.today()[:7])["refused"]


def test_a_month_is_compared_with_the_last_signed_one(kernel):
    desk = _user(kernel, "USR-113")
    first = svc.office(kernel, desk)
    joins = first["lines"][0]
    earlier = [{"state": "signed", "month": "2020-01", "lines": first["lines"][1:]}]
    seen = svc.against_last(first["lines"], first["month"], earlier)
    assert seen["added"] == [joins["name"]] and seen["gone"] == [] and seen["people"][1] - seen["people"][0] == 1
    pay = next(r for r in seen["rows"] if r["label"] == "Pay")
    assert pay["now"] - pay["then"] == joins["gross"]
    assert svc.against_last(first["lines"], "2019-12", earlier) is None


def test_a_person_with_no_state_stops_the_run_instead_of_being_guessed(kernel, monkeypatch):
    state_of = svc.org.state_of
    monkeypatch.setattr(svc.org, "state_of", lambda k, person_id: None if person_id == "EMP-3310" else state_of(k, person_id))
    _, blocked = svc.work_out(kernel, kernel.clock.today()[:7])
    assert [b["person_id"] for b in blocked] == ["EMP-3310"] and "no office or state on record" in blocked[0]["why"]
