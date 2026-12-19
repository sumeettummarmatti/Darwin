"""State rules: resolved by the branch's state; statutory limits refuse a bad value with the clause; a Haryana
change moves a Haryana exit case's F&F target; a case whose F&F clock is running keeps its pinned version;
leave reads the state entitlement; make live once under retries; only HR may change the rules.

One seeded kernel for the module (seeding takes a while). Making a version live writes into a temporary copy
of `policies/`, never the repo's. The test that moves the clock runs last and puts it back.
"""

from __future__ import annotations

import shutil
from datetime import date, timedelta

import pytest
import yaml
from fastapi.testclient import TestClient

from apps.api.routes import _exit_v2_service as exits
from apps.api.routes import _state_rules_service as svc
from core import config, org
from core.kernel import Kernel
from core.rules.packs import PackLoadError, parse_pack
from tools.seed import seed

HR_HEAD = {"id": "USR-103", "name": "Deepa Krishnan", "roles": ["hr_head", "hr_business_partner"]}
HARYANA_CASE_PERSON = "EMP-5017"          # seeded by tools/seed_modules/state_rules.py, still serving notice


@pytest.fixture(scope="module")
def k(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("state_rules")
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("SETU_VAR", str(tmp))
        mp.setenv("SETU_MODEL_PROFILE", "sim")
        kernel = Kernel(tmp / "setu.db", tmp / "mocks.db")
        seed(kernel)
        yield kernel
        kernel.store.close()


@pytest.fixture(scope="module")
def own_policies(tmp_path_factory):
    """One private copy of policies/ for the module, so versions made live here stack up as they would for real."""
    root = tmp_path_factory.mktemp("root")
    shutil.copytree(config.ROOT / "policies", root / "policies")
    for name in ("workflows", "skills", "connectors", "config", "data"):
        (root / name).symlink_to(config.ROOT / name)
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(config, "ROOT", root)
        mp.setattr(config, "POLICIES_DIR", root / "policies")
        yield root


def _settle(k):
    for _ in range(30):
        if k.orchestrator.tick() == 0:
            return


def _case_of(k, person):
    row = k.store.one("SELECT * FROM exit_v2_cases WHERE person_id=? ORDER BY created_at DESC", (person,))
    return exits.case_view(k, row)


def _resign_and_accept(k, person):
    case = exits.start_case(k, user_id="USR-101", person_id=person, letter_text="I resign.")
    for _ in range(4):
        item = k.queue.open_for_step(case["run_id"], "accept_resignation")
        if item is None:
            break
        step = item["packet"]["approver_chain"]["steps"][len(item["approvals"])]
        k.decide(item["id"], step["users"][0], "approve", context_hash=item["context_hash"])
    _settle(k)
    return _case_of(k, person)


def _plus(day, n):
    return (date.fromisoformat(day) + timedelta(days=n)).isoformat()


# ── resolution ────────────────────────────────────────────────────────────────

def test_rules_follow_the_branch_state(k):
    assert org.state_of(k, "EMP-3310") == "Karnataka"
    karnataka = svc.rules_for_state(k, "Karnataka")
    assert karnataka["fnf_days"] == 3 and karnataka["casual_leave_days"] == 12 and karnataka["pf_applies"] is True
    dubai = svc.rules_for_state(k, "Dubai")
    assert dubai["jurisdiction"] == "UAE" and dubai["pf_applies"] is False and dubai["gratuity_min_years"] == 1
    assert svc.fnf_rule_for(k, "EMP-3310", k.clock.today())["state"] == "Karnataka"
    assert svc.rules_for_state(k, None)["fnf_days"] == 3                     # unknown: the national default


def test_seeded_haryana_case_uses_haryana_rule(k):
    case = _case_of(k, HARYANA_CASE_PERSON)
    assert case["fnf_rule"]["state"] == "Haryana" and case["fnf_rule"]["pack"] == "state_rules@v1"
    assert case["fnf_due_on"] == _plus(case["last_working_day"], 3)


def test_leave_longer_than_the_state_entitlement_is_an_exception(k):
    run_id = k.orchestrator.start("leave", subject_id="EMP-3310", principal=k.principal("USR-3310"),
                                  inputs={"person_id": "EMP-3310", "leave_type": "casual", "days": 13, "start_date": "2027-03-01"})
    _settle(k)
    steps = k.orchestrator.steps(run_id)
    assert steps["state_entitlement"]["outputs"]["yearly_entitlement"] == 12          # Karnataka casual leave
    assert steps["evaluate"]["outputs"]["route"] == "exception" and "LV-000" in steps["evaluate"]["outputs"]["rule_ids"]
    assert k.queue.open_for_step(run_id, "policy_exception") is not None


# ── statutory limits ──────────────────────────────────────────────────────────

@pytest.mark.parametrize("edits, clause", [
    ({"Haryana": {"fnf_days": 10}}, "SR-C5"),
    ({"Karnataka": {"earned_leave_days": 10}}, "SR-C1"),
    ({"Haryana": {"gratuity_min_years": 6}}, "SR-C3"),
    ({"Telangana": {"pf_applies": False}}, "SR-C4"),
    ({"Karnataka": {"sick_leave_days": 5}}, "SR-C2"),
])
def test_a_value_less_generous_than_the_law_is_refused_with_its_clause(k, edits, clause):
    result = svc.check(k, edits)
    assert not result["ok"] and clause in result["errors"][0]


def test_the_pack_itself_refuses_to_load_below_the_floor(k):
    raw = yaml.safe_load(open(config.ROOT / "policies" / "state_rules.v1.yaml"))
    raw["tables"]["earned_leave_days"]["Haryana"] = 12
    with pytest.raises(PackLoadError, match="SR-C1"):
        parse_pack(raw, "<test>")


def test_statutory_limits_and_back_dating_cannot_be_edited(k):
    with pytest.raises(svc.StateRulesError, match="statutory limit"):
        svc.check(k, {"Haryana": {"max_fnf_days": 30}})
    with pytest.raises(svc.StateRulesError, match="never earlier"):
        svc.check(k, {"Haryana": {"fnf_days": 2}}, effective_from=_plus(k.clock.today(), -1))


# ── a Haryana change moves a Haryana case ─────────────────────────────────────

def test_haryana_change_moves_the_haryana_case_once_under_retries(k, own_policies):
    before = _case_of(k, HARYANA_CASE_PERSON)
    checked = svc.check(k, {"Haryana": {"fnf_days": 5}})
    assert checked["ok"]
    moving = {c["case_id"]: c for c in checked["impact"]["exit_cases_moving"]}
    assert moving[before["id"]]["new_due"] == _plus(before["last_working_day"], 5)

    results = [svc.activate(k, HR_HEAD, {"Haryana": {"fnf_days": 5}}) for _ in range(5)]
    assert [r["ok"] for r in results] == [True, False, False, False, False]          # then "nothing changed"
    assert len(list((own_policies / "policies").glob("state_rules.v*.yaml"))) == 2

    after = _case_of(k, HARYANA_CASE_PERSON)
    assert after["fnf_due_on"] == _plus(before["last_working_day"], 5) and after["fnf_rule"]["pack"] == "state_rules@v2"
    karnataka_case = next(c for c in exits.list_cases(k) if (c.get("fnf_rule") or {}).get("state") == "Karnataka")
    assert karnataka_case["fnf_rule"]["days"] == 3                                    # other states untouched
    assert k.store.one("SELECT * FROM audit WHERE action='state_rules.make_live'") is not None


def test_only_hr_may_see_or_change_the_rules(k, tmp_path, monkeypatch):
    monkeypatch.setenv("SETU_VAR", str(tmp_path))
    monkeypatch.setenv("SETU_WORKER", "0")
    from apps.api import server
    server.holder.kernel = None
    with TestClient(server.app) as client:
        def login(user):
            assert client.post("/api/auth/login", json={"user_id": user, "password": "demo1234"}).status_code == 200
        login("USR-3310")                                                              # an employee
        assert client.get("/api/state_rules").status_code == 403
        assert client.post("/api/approvals/check", json={"draft": {}}).status_code == 403
        login("USR-103")
        assert client.get("/api/state_rules").json()["ref"].startswith("state_rules@v")
        assert client.get("/api/approvals").json()["ref"] == "approval_chains@v1"
        r = client.post("/api/approvals/test", json={"action": "exit.accept_resignation", "person_id": "EMP-3310"}).json()
        assert [s["names"] for s in r["chain"]["steps"]] == [["Rohan Das"], ["Priya Raman"]]
    server.holder.kernel.store.close()
    server.holder.kernel = None


# ── a running F&F clock keeps its version (runs last: moves the clock) ────────

def test_a_case_whose_clock_is_running_keeps_its_pinned_version(k, own_policies):
    pinned = _resign_and_accept(k, "EMP-5025")                                         # Data, Gurugram (Haryana)
    lwd = pinned["last_working_day"]
    shift = (date.fromisoformat(lwd) - date.fromisoformat(k.clock.today())).days + 2
    k.clock.advance(shift * 86400)                                                     # two days after the last day
    try:
        due_before = _case_of(k, "EMP-5025")["fnf_due_on"]
        version_before = _case_of(k, "EMP-5025")["fnf_rule"]["pack"]
        result = svc.activate(k, HR_HEAD, {"Haryana": {"fnf_days": 2}})
        assert result["ok"]
        assert any(c["case_id"] == pinned["id"] for c in result["impact"]["exit_cases_pinned"])
        after = _case_of(k, "EMP-5025")
        assert after["fnf_due_on"] == due_before and after["fnf_rule"]["pack"] == version_before
    finally:
        k.clock.advance(-shift * 86400)
