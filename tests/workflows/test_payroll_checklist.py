"""The payroll checklist: HR ticks, Finance reads, and it closes when the month goes to Finance."""
import pytest

from apps.api.routes import _payroll_checklist_service as svc
from apps.api.routes import _payroll_service as payroll


def _user(k, user_id):
    return next(u for u in k.users() if u["id"] == user_id)


def test_a_tick_says_who_looked_and_is_recorded_once(kernel):
    month, hr = kernel.clock.today()[:7], _user(kernel, "USR-113")
    start = svc.page(kernel, hr, month)["left"]
    for _ in range(3):
        page = svc.tick(kernel, hr, month, "leave", True)
    assert page["left"] == start - 1 and next(i for i in page["items"] if i["id"] == "leave")["by"] == hr["name"]
    assert kernel.store.one("SELECT COUNT(*) n FROM audit WHERE action='payroll.checklist.ticked'")["n"] == 1
    assert svc.tick(kernel, hr, month, "leave", False)["left"] == start


def test_finance_reads_it_and_employees_do_not(kernel):
    month = kernel.clock.today()[:7]
    assert not svc.page(kernel, _user(kernel, "USR-104"), month)["may_tick"]
    with pytest.raises(payroll.PayrollError, match="ticked by HR"):
        svc.tick(kernel, _user(kernel, "USR-104"), month, "leave", True)
    with pytest.raises(payroll.PayrollError, match="see the pay run"):
        svc.page(kernel, _user(kernel, "USR-3310"), month)


def test_it_closes_once_the_month_has_gone_to_finance(kernel, monkeypatch):
    month, hr = kernel.clock.today()[:7], _user(kernel, "USR-113")
    with pytest.raises(payroll.PayrollError, match="not on the checklist"):
        svc.tick(kernel, hr, month, "party", True)
    monkeypatch.setattr(svc, "_state", lambda *a: "waiting")
    with pytest.raises(payroll.PayrollError, match="before the month goes"):
        svc.tick(kernel, hr, month, "leave", True)
