"""Approval chains: resolution by department, entity and grade; the reserved registry is the minimum; nobody
approves their own request; no chain means exactly the old behaviour; make live; retries; the AI refused.

One seeded kernel for the module (seeding takes a while); each test uses its own people so they don't interfere.
Tests that make a version live write into a temporary copy of `policies/`, never the repo's.
"""

from __future__ import annotations

import copy
import shutil
from pathlib import Path

import pytest
import yaml

from apps.api.routes import _approvals_service as svc
from core import approvals, config
from core.kernel import Kernel
from core.queue import QueueError
from core.registry import Registry
from core.rules.packs import parse_pack
from core.types import Principal
from tools.seed import seed

ROHAN, ARJUN, PRIYA, SANA, SAMEER, HR_HEAD = "USR-111", "USR-102", "USR-101", "USR-108", "USR-114", "USR-103"


@pytest.fixture(scope="module")
def k(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("approvals")
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("SETU_VAR", str(tmp))
        mp.setenv("SETU_MODEL_PROFILE", "sim")
        kernel = Kernel(tmp / "setu.db", tmp / "mocks.db")
        seed(kernel)
        yield kernel
        kernel.store.close()


@pytest.fixture
def own_policies(tmp_path, monkeypatch):
    """A private copy of policies/ (the rest symlinked), so making a version live never touches the repo."""
    root = tmp_path / "root"
    root.mkdir()
    shutil.copytree(config.ROOT / "policies", root / "policies")
    for name in ("workflows", "skills", "connectors", "config", "data"):
        (root / name).symlink_to(config.ROOT / name)
    monkeypatch.setattr(config, "ROOT", root)
    monkeypatch.setattr(config, "POLICIES_DIR", root / "policies")
    return root


def _settle(k):
    for _ in range(30):
        if k.orchestrator.tick() == 0:
            return


def _pack(k):
    return k.registry.pack(approvals.PACK)


def _raw(k):
    return copy.deepcopy(_pack(k).raw)


def _leave(k, person, days, leave_type="earned"):
    run_id = k.orchestrator.start("leave", subject_id=person, inputs={"person_id": person, "leave_type": leave_type,
                                                                     "days": days, "start_date": "2027-02-01"},
                                  principal=k.principal(HR_HEAD))
    _settle(k)
    return run_id


# ── resolution ────────────────────────────────────────────────────────────────

def test_engineering_leave_names_the_manager_and_the_rule(k):
    chain = approvals.approvers_for(k, "leave.manager_approve", "EMP-3310", amount=7)
    assert chain["rule_id"] == "AC-003" and chain["pack"] == "approval_chains@v1"
    assert [(s["role"], s["users"]) for s in chain["steps"]] == [("reporting_manager", [ROHAN])]
    assert chain["facts"]["department"] == "DEP-ENG" and chain["facts"]["state"] == "Karnataka"


def test_sales_long_leave_adds_the_department_head_and_dubai_adds_hr(k):
    sales = next(r["id"] for r in svc.people(k) if r["department"] == "Sales" and r["state"] == "Maharashtra")
    chain = approvals.approvers_for(k, "leave.manager_approve", sales, amount=7)
    assert chain["rule_id"] == "AC-001" and [s["role"] for s in chain["steps"]] == ["reporting_manager", "dept_head"]
    short = approvals.approvers_for(k, "leave.manager_approve", sales, amount=3)
    assert short["rule_id"] == "AC-003"
    dubai = next(r["id"] for r in svc.people(k) if r["state"] == "Dubai" and r["department"] == "Operations")
    chain = approvals.approvers_for(k, "leave.manager_approve", dubai, amount=2)
    assert chain["rule_id"] == "AC-002" and chain["steps"][1]["role"] == "hr_business_partner"


def test_a_senior_resignation_goes_two_levels_up(k):
    chain = approvals.approvers_for(k, "exit.accept_resignation", "EMP-2101")          # Rohan, L6
    assert chain["rule_id"] == "AC-010"
    first, second, hr = chain["steps"]
    assert first["users"] == [SAMEER]
    assert second["users"] == [] and "nobody eligible" in second["why"]               # the CEO has no sign-in
    assert hr["users"] == [PRIYA]


def test_amount_skips_an_optional_step(k):
    small = approvals.approvers_for(k, "headcount.approve", "EMP-3310", amount=1_200_000)
    big = approvals.approvers_for(k, "headcount.approve", "EMP-3310", amount=6_000_000)
    assert [s["role"] for s in small["steps"]] == ["dept_head", "finance_controller"]
    assert small["skipped"][0]["role"] == "hr_head"
    assert [s["role"] for s in big["steps"]] == ["dept_head", "finance_controller", "hr_head"]
    assert small["steps"][1]["users"] == ["USR-104"]                                   # the Finance Controller position


# ── nobody approves their own request ─────────────────────────────────────────

def test_a_department_head_is_never_named_for_their_own_request(k):
    chain = approvals.approvers_for(k, "headcount.approve", "EMP-1102", amount=100)   # Arjun heads Data
    assert chain["steps"][0]["users"] == [SAMEER] and "next manager up" in chain["steps"][0]["why"]
    assert ARJUN in chain["excluded_users"]


def test_requester_is_never_named(k):
    chain = approvals.approvers_for(k, "headcount.approve", "EMP-3310", SAMEER, amount=100)
    assert SAMEER not in chain["steps"][0]["users"] and chain["steps"][0]["users"] == []
    assert SAMEER in chain["excluded_users"]


def test_self_approval_is_refused_by_the_queue_even_on_an_any_holder_step(k):
    raw = _raw(k)
    raw["tables"]["chains"]["career_default"]["steps"] = [{"role": "hr_business_partner", "approver": "role"}]
    pack = parse_pack(raw, "<test>")
    chain = approvals.approvers_for(k, "career.approve_move", "EMP-1101", pack=pack)  # Priya is an HR partner
    item = k.queue.create(kind="reserved", title="Move", question="Approve Priya's move to Product?",
                          packet={"approver_chain": chain, "subject": {"display_name": "Priya Raman"}},
                          approver_roles=["hr_business_partner"], action="career.approve_move")
    with pytest.raises(QueueError, match="own request") as refused:
        k.queue.decide(item["id"], k.principal(PRIYA), "approve", context_hash_seen=item["context_hash"])
    assert refused.value.status == 403
    done = k.queue.decide(item["id"], k.principal(SANA), "approve", context_hash_seen=item["context_hash"])
    assert done["status"] == "decided"


# ── the reserved registry is the minimum ──────────────────────────────────────

def test_a_chain_that_drops_a_required_role_fails_validation(k):
    raw = _raw(k)
    raw["tables"]["chains"]["exit_default"]["steps"] = [{"role": "reporting_manager", "approver": "manager", "level": 1}]
    errors = approvals.check_chains(parse_pack(raw, "<test>"), k.registry.reserved)
    assert any("exit_default" in e and "hr_business_partner" in e and "never remove" in e for e in errors)


def test_a_chain_cannot_drop_legal_from_a_termination_or_make_it_skippable(k):
    raw = _raw(k)
    raw["tables"]["chains"]["terminate"] = {"action": "discipline.terminate", "steps": [{"role": "hr_head"}]}
    raw["rules"].append({"id": "AC-090", "match": {"action": "discipline.terminate"},
                         "when": "action == 'discipline.terminate'", "then": {"chain": "'terminate'"}})
    raw["tests"] = [t for t in raw["tests"] if "discipline.terminate" not in str(t)]
    errors = approvals.check_chains(parse_pack(raw, "<test>"), k.registry.reserved)
    assert any("legal" in e for e in errors)
    raw["tables"]["chains"]["terminate"]["steps"] = [{"role": "hr_head"}, {"role": "legal", "skip_if_amount_under": 10}]
    assert any("legal" in e for e in approvals.check_chains(parse_pack(raw, "<test>"), k.registry.reserved))
    raw["tables"]["chains"]["terminate"]["steps"] = [{"role": "hr_business_partner"}, {"role": "hr_head"}, {"role": "legal"}]
    assert approvals.check_chains(parse_pack(raw, "<test>"), k.registry.reserved) == []      # adding a step is fine


def test_hrx_validate_reports_a_weakened_chain(k, own_policies):
    path = own_policies / "policies" / "approval_chains.v1.yaml"
    raw = yaml.safe_load(path.read_text())
    raw["tables"]["chains"]["offer_default"]["steps"].pop()                            # drop the Finance Controller
    path.write_text(yaml.safe_dump(raw, sort_keys=False))
    registry = Registry.load(k.transport, strict=False, root=own_policies)
    assert any("offer_default" in p.message and "finance_controller" in p.message for p in registry.problems)


def test_a_when_that_disagrees_with_its_match_is_refused(k):
    raw = _raw(k)
    raw["rules"][2]["when"] = "action == 'leave.manager_approve' and amount > 99"
    errors = approvals.check_chains(parse_pack(raw, "<test>", require_tests=False), k.registry.reserved)
    assert any("AC-003" in e and "does not say the same" in e for e in errors)


# ── the workflow path ─────────────────────────────────────────────────────────

def test_leave_happy_path_only_the_named_manager_may_decide(k):
    run_id = _leave(k, "EMP-3310", 7)
    item = k.queue.open_for_step(run_id, "manager_approval")
    chain = item["packet"]["approver_chain"]
    assert chain["steps"][0]["users"] == [ROHAN] and item["approver_roles"] == ["reporting_manager"]
    assert {"pack": "approval_chains@v1", "rule_ids": ["AC-003"]} in item["packet"]["clauses"]
    with pytest.raises(QueueError, match="Rohan Das"):
        k.decide(item["id"], ARJUN, "approve", context_hash=item["context_hash"])  # also a manager, not Rahul's
    k.decide(item["id"], ROHAN, "approve", context_hash=item["context_hash"])
    _settle(k)
    assert k.orchestrator.steps(run_id)["book_leave"]["status"] == "done"


def test_retry_storm_one_queue_item_one_receipt_one_booking(k):
    run_id = _leave(k, "EMP-2207", 6)
    for _ in range(5):
        k.orchestrator.advance(run_id)
    items = [i for i in k.queue.list(None) if i["run_id"] == run_id and i["step_id"] == "manager_approval"]
    assert len(items) == 1
    item = items[0]
    user = item["packet"]["approver_chain"]["steps"][0]["users"] or [ROHAN]
    outcomes = []
    for _ in range(5):
        try:
            k.decide(item["id"], user[0], "approve", context_hash=item["context_hash"])
            outcomes.append("ok")
        except QueueError as exc:
            outcomes.append(exc.status)
    assert outcomes == ["ok", 409, 409, 409, 409]
    for _ in range(5):
        _settle(k)
    receipts = k.store.query("SELECT * FROM receipts WHERE queue_id=?", (item["id"],))
    bookings = [r for r in k.mocks.records("hr", None) if "EMP-2207" in str(r) and "2027-02-01" in str(r)] \
        if hasattr(k.mocks, "records") else []
    assert len(receipts) == 1 and len(bookings) <= 1
    assert k.store.one("SELECT COUNT(*) AS n FROM outbox WHERE idem_key LIKE 'leave:EMP-2207:earned:2027-02-01%'")["n"] == 1


def test_the_ai_cannot_decide_a_chained_approval(k):
    run_id = _leave(k, "EMP-5009", 7)                                                   # a Data analyst in Gurugram
    item = k.queue.open_for_step(run_id, "manager_approval")
    agent = Principal(id="agent:leave@v2", kind="agent", name="leave agent")
    with pytest.raises(QueueError) as refused:
        k.queue.decide(item["id"], agent, "approve", context_hash_seen=item["context_hash"])
    assert refused.value.status == 403


def test_no_chain_behaves_exactly_as_before(k):
    run_id = _leave(k, "EMP-5019", 400)                                                 # over balance: HR Head exception
    item = k.queue.open_for_step(run_id, "policy_exception")
    assert "approver_chain" not in item["packet"] and item["approver_roles"] == ["hr_head"]
    assert approvals.approvers_for(k, "policy.grant_exception", "EMP-5019") is None
    assert svc.test_it(k, "discipline.terminate", "EMP-3310")["fallback"]["roles"] == ["hr_head", "legal"]


# ── the screen's service: check, impact, make live ────────────────────────────

def test_make_live_changes_new_approvals_and_keeps_waiting_ones(k, own_policies):
    waiting_run = _leave(k, "EMP-5041", 8)                                              # Data: Arjun's team
    waiting = k.queue.open_for_step(waiting_run, "manager_approval")
    assert waiting["packet"]["approver_chain"]["steps"][0]["users"] == [ARJUN]

    draft = svc.overview(k)["draft"]
    draft["chains"]["leave_data_long"] = {"action": "leave.manager_approve", "label": "Long leave in Data",
                                          "steps": [{"role": "reporting_manager", "approver": "manager", "level": 1},
                                                    {"role": "dept_head", "approver": "user", "user": SAMEER}]}
    draft["rules"].insert(0, {"id": "", "label": "Data, more than 5 days", "chain": "leave_data_long",
                              "match": {"action": "leave.manager_approve", "department": ["DEP-DATA"], "amount_over": 5}})
    checked = svc.check(k, draft)
    assert checked["ok"], checked
    assert any(i["queue_id"] == waiting["id"] for i in checked["impact"])

    live = svc.activate(k, {"id": HR_HEAD, "name": "Deepa Krishnan"}, draft)
    assert live["ok"] and live["ref"] == "approval_chains@v2"
    assert (own_policies / "policies" / "approval_chains.v2.yaml").exists()

    fresh = approvals.approvers_for(k, "leave.manager_approve", "EMP-5043", amount=8)
    assert fresh["pack"] == "approval_chains@v2" and [s["users"] for s in fresh["steps"]] == [[ARJUN], [SAMEER]]
    assert k.queue.get(waiting["id"])["packet"]["approver_chain"]["pack"] == "approval_chains@v1"   # pinned
    entry = k.store.one("SELECT * FROM audit WHERE action='approval_chains.make_live'")
    assert entry is not None


def test_check_refuses_a_rule_that_can_never_fire(k):
    draft = svc.overview(k)["draft"]
    catch_all = next(r for r in draft["rules"] if r["id"] == "AC-003")
    draft["rules"].remove(catch_all)
    draft["rules"].insert(0, catch_all)                                                 # now AC-001/002 are dead
    result = svc.check(k, draft)
    assert not result["ok"] and "AC-001" in " ".join(result["errors"])


def test_check_refuses_a_draft_that_weakens_the_registry(k):
    draft = svc.overview(k)["draft"]
    draft["chains"]["offer_default"]["steps"] = [{"role": "hr_head", "approver": "role"}]
    result = svc.check(k, draft)
    assert not result["ok"] and "finance_controller" in " ".join(result["errors"])
