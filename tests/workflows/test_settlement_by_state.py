"""The state rules HR edits decide what a leaver is paid, not only what the screen shows."""

import pytest

from core import org
from tests.conftest import settle


@pytest.mark.parametrize("state, eligible, pf, days", [("Dubai", True, 0, 14), ("Haryana", False, 1800, 2)])
def test_the_exit_settlement_follows_the_employees_state(kernel, state, eligible, pf, days):
    person = next(p for p in (kernel.sor.person(r["id"]) for r in kernel.store.query(
        "SELECT id FROM people WHERE kind='employee' ORDER BY id"))
        if p["attrs"].get("status") == "active" and org.state_of(kernel, p["id"]) == state and "2023-01-01" < p["attrs"]["date_of_joining"] < "2025-06-01"
        and p["attrs"]["basic_monthly"] >= 15000)
    run_id = kernel.orchestrator.start("exit", subject_id=person["id"], principal=kernel.principal("USR-103"), inputs={})
    settle(kernel)
    steps = kernel.orchestrator.steps(run_id)
    paid, terms = steps["compute_settlement_preview"]["outputs"], steps["state_terms"]["outputs"]
    assert terms["fnf_days"] == days and "SR-007" in terms["rule_ids"]
    assert paid["policy"] == "settlement.in@v5" and "ST-003" in paid["rule_ids"]
    assert paid["gratuity_eligible"] is eligible and (paid["gratuity_amount"] > 0) is eligible
    assert paid["epf_employer_on_final"] == pf


@pytest.mark.parametrize("kind, eligible", [("fixed_term", True), ("permanent", False)])
def test_a_fixed_term_leaver_gets_gratuity_after_one_year(kernel, kind, eligible):
    """Code on Social Security 2020, s.53: one year for a fixed term, five for everyone else."""
    person = next(p for p in kernel.sor.people("employee") if p["attrs"].get("status") == "active"
                  and org.state_of(kernel, p["id"]) == "Karnataka" and "2023-01-01" < p["attrs"]["date_of_joining"] < "2025-06-01")
    kernel.sor.update_attrs(person["id"], {"employment_type": kind, "contract_notice_days": 30}, "human:USR-113", "test")
    run_id = kernel.orchestrator.start("exit", subject_id=person["id"], principal=kernel.principal("USR-103"), inputs={})
    settle(kernel)
    paid = kernel.orchestrator.steps(run_id)["compute_settlement_preview"]["outputs"]
    assert paid["gratuity_eligible"] is eligible and (paid["gratuity_amount"] > 0) is eligible
