"""A loan still owed when someone leaves: the live figure, taken once, from the leave payout only."""
import pytest

from apps.api.routes import _exit_v2_service as exits
from apps.api.routes import _pay_extras_service as extras
from apps.api.routes import _payroll_service as payroll
from tests.conftest import settle
from tests.workflows.test_exit_v2 import _done, _voluntary
from tests.workflows.test_pay_extras import RAHUL, VIKRAM, _approve, _ask, _line, _run, _user


def _cleared_with_loan(kernel, amount=30000):
    _ask(kernel, RAHUL, kind="loan", amount=amount, months=10)
    _approve(kernel, "loan")
    assert _run(kernel)["loan_paid_out"] == amount
    case = _voluntary(kernel)
    for task in ("clearance_it", "clearance_admin", "clearance_hr_ops"):
        _done(kernel, case["id"], task)
    settle(kernel)
    return case


def _confirm(kernel, case):
    item = kernel.queue.open_for_step(case["run_id"], "confirm_loan")
    kernel.decide(item["id"], VIKRAM, "submit", context_hash=item["context_hash"], values={"loan_left": extras.confirming_loan(kernel, item)})
    settle(kernel)
    return kernel.orchestrator.steps(case["run_id"])["compute_settlement"]["outputs"]


def test_the_loan_comes_out_of_the_leave_payout_once(kernel):
    case = _cleared_with_loan(kernel)
    assert kernel.queue.open_for_step(case["run_id"], "payroll_sign_off") is None      # not before Finance confirms
    out = _confirm(kernel, case)
    assert out["loan_recovered"] + out["loan_still_owed"] == 30000 and out["loan_recovered"] > 0
    assert out["settlement_total"] == out["gratuity_amount"] + out["leave_encashment"] - out["loan_recovered"]
    assert kernel.queue.open_for_step(case["run_id"], "payroll_sign_off")
    assert _line(kernel)["loan_due"] == min(3000, out["loan_still_owed"])               # no salary takes it a second time
    assert extras.page(kernel, _user(kernel, RAHUL))["mine"][0]["left"] == out["loan_still_owed"]


def test_an_instalment_paid_after_resigning_is_counted(kernel):
    case = _cleared_with_loan(kernel)
    _run(kernel)
    assert extras.owed(kernel, "EMP-3310") == 27000
    out = _confirm(kernel, case)
    assert out["loan_recovered"] + out["loan_still_owed"] == 27000


def test_without_a_loan_nobody_is_asked(kernel):
    case = _voluntary(kernel)
    steps = kernel.orchestrator.steps(case["run_id"])
    assert steps["compute_settlement"]["outputs"]["loan_recovered"] == 0 and kernel.queue.open_for_step(case["run_id"], "confirm_loan") is None


def test_no_new_loan_once_leaving(kernel):
    exits.start_case(kernel, user_id="USR-101", person_id="EMP-3310")
    with pytest.raises(payroll.PayrollError, match="leaving"):
        _ask(kernel, RAHUL, kind="loan", amount=10000, months=3)
