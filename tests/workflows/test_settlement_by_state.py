"""The state rules HR edits decide what a leaver is paid, not only what the screen shows."""

import pytest

from core import org
from tests.conftest import settle


@pytest.mark.parametrize("state, eligible, pf, days", [("Dubai", True, 0, 14), ("Haryana", False, 1800, 3)])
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
    assert paid["policy"] == "settlement.in@v4" and "ST-003" in paid["rule_ids"]
    assert paid["gratuity_eligible"] is eligible and (paid["gratuity_amount"] > 0) is eligible
    assert paid["epf_employer_on_final"] == pf
