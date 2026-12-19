"""Speak up: sensitive matters never reach a model, no person identifier is stored, k_min hides small themes and
refuses narrowing filters, retries store one entry, and the AI decides nothing."""
from __future__ import annotations

import json

import pytest

from apps.api.routes import _grievance_service as svc
from core.types import Principal, ProposedAction


def _user(k, uid):
    return next(u for u in k.users() if u["id"] == uid)


def _model_calls(k):
    return k.store.one("SELECT COUNT(*) AS n FROM model_calls")["n"]


@pytest.mark.parametrize("category,action", [("posh", "posh.complaint"), ("bullying", "grievance.complaint"),
                                             ("safety", "grievance.complaint"), ("whistleblowing", "whistleblower.report")])
def test_sensitive_category_is_route_only_and_never_calls_a_model(kernel, category, action):
    before_models, before_rows = _model_calls(kernel), kernel.store.one("SELECT COUNT(*) AS n FROM grievance_feedback")["n"]
    out = svc.submit(kernel, _user(kernel, "USR-3310"), {"category": category, "text": "Something happened at the offsite.",
                                                         "idempotency_key": f"t-{category}-0123456789abcdef"})
    assert out["anonymous"] is False
    item = kernel.queue.get(out["queue_id"])
    assert item["kind"] == "route_only" and item["action"] == action
    assert item["approver_roles"] == [kernel.registry.reserved.route_only[action]]
    svc.group_pending(kernel, "USR-103")                     # even an HR batch run afterwards does not see it
    assert _model_calls(kernel) == before_models
    assert kernel.store.one("SELECT COUNT(*) AS n FROM grievance_feedback")["n"] == before_rows
    runs = kernel.store.query("SELECT inputs FROM workflow_runs WHERE workflow='feedback_theme'")
    assert all("offsite" not in r["inputs"] for r in runs)
    assert all("offsite" not in r["outbound_payload"] for r in kernel.store.query("SELECT outbound_payload FROM model_calls"))


def test_anonymous_feedback_stores_no_person_identifier(kernel):
    rahul = _user(kernel, "USR-3310")
    out = svc.submit(kernel, rahul, {"category": "general", "idempotency_key": "t-anon-0123456789abcdef",
                                     "text": "Rohan Das keeps the VPN broken, email me at rahul.menon@tbo-synthetic.example or 9876543210."})
    assert out["anonymous"] and out["receipt"]
    row = kernel.store.one("SELECT * FROM grievance_feedback WHERE receipt_hash=?", (svc._hash(out["receipt"]),))
    blob = json.dumps(row).lower()
    for identifier in ("emp-3310", "usr-3310", "rahul", "menon", "rohan", "9876543210", "@", out["receipt"].lower(), "t-anon"):
        assert identifier not in blob, identifier
    assert len(row["day"]) == 10                            # the date only, no time
    assert row["department_id"] == "DEP-ENG" and row["entity_id"] == "ENT-VTSL"
    assert set(row) == {"id", "receipt_hash", "day", "entity_id", "department_id", "text", "theme", "sentiment", "grouped",
                        "wants_reply", "reply", "reply_day", "replied_by"}
    assert "[a person]" in row["text"] and "[email removed]" in row["text"] and "[phone removed]" in row["text"]
    # Nothing written at submission time either: no audit entry, no workflow run.
    assert not kernel.store.query("SELECT 1 FROM audit WHERE actor LIKE '%USR-3310%' AND action LIKE 'grievance%'")


def test_small_department_is_not_recorded(kernel):
    tanvi = _user(kernel, "USR-2207")       # Product has 16 people; shrink the rule to see the switch
    out = svc.submit(kernel, tanvi, {"category": "general", "text": "The canteen menu never changes.",
                                     "idempotency_key": "t-prod-0123456789abcdef"})
    assert out["department_kept"] is True
    legal_user = {"id": "seed:legal", "person_id": next(p for p in __import__("core.org", fromlist=["x"]).people_in(kernel, "DEP-LEGAL")),
                  "roles": ["employee"], "name": "x"}
    out = svc.submit(kernel, legal_user, {"category": "general", "text": "The canteen menu never changes at all.",
                                          "idempotency_key": "t-legal-0123456789abcdef"})
    assert out["department_kept"] is False                  # Legal has 6 people, below min_department_size (GR-007)


def test_theme_of_four_hidden_fifth_reveals_it(kernel):
    hr = _user(kernel, "USR-103")
    labels = [t["label"] for t in svc.insights(kernel, hr)["themes"]]
    assert "Team culture" not in labels and "Workload and hours" in labels
    svc.submit(kernel, _user(kernel, "USR-3310"), {"category": "general", "idempotency_key": "t-team-0123456789abcdef",
                                                   "text": "Team morale is low and nobody gets recognition."})
    view = svc.insights(kernel, hr)
    culture = next(t for t in view["themes"] if t["label"] == "Team culture")
    assert culture["count"] == 5 and 0 < len(culture["quotes"]) <= 3


def test_narrowing_filter_is_refused(kernel):
    hr = _user(kernel, "USR-103")
    view = svc.insights(kernel, hr)
    assert "DEP-FIN" not in [d["id"] for d in view["filters"]["departments"]]       # 3 entries: never offered
    with pytest.raises(svc.GrievanceError) as err:
        svc.insights(kernel, hr, department="DEP-FIN")
    assert err.value.status == 422 and err.value.why["rule"] == "GR-006"
    assert svc.insights(kernel, hr, department="DEP-ENG")["total"] >= 5


def test_complementary_suppression():
    assert svc.suppress({"a": 5, "b": 3}, 8, 5) == {"a": None, "b": None}   # 8 - 5 would reveal b = 3
    assert svc.suppress({"a": 7, "b": 5}, 12, 5) == {"a": 7, "b": 5}
    assert svc.suppress({"a": 6, "b": 0}, 6, 5) == {"a": 6, "b": 0}


def test_manager_cannot_open_insights(kernel):
    with pytest.raises(svc.GrievanceError) as err:
        svc.insights(kernel, _user(kernel, "USR-111"))
    assert err.value.status == 403


def test_retry_storm_stores_one_entry_and_one_receipt(kernel):
    rahul = _user(kernel, "USR-3310")
    before = kernel.store.one("SELECT COUNT(*) AS n FROM grievance_feedback")["n"]
    receipts = {svc.submit(kernel, rahul, {"category": "general", "text": "Parking is full by nine.",
                                           "idempotency_key": "storm-0123456789abcdef"})["receipt"] for _ in range(5)}
    assert len(receipts) == 1
    assert kernel.store.one("SELECT COUNT(*) AS n FROM grievance_feedback")["n"] == before + 1


def test_harassment_text_in_general_feedback_is_not_stored(kernel):
    before = kernel.store.one("SELECT COUNT(*) AS n FROM grievance_feedback")["n"]
    with pytest.raises(svc.GrievanceError) as err:
        svc.submit(kernel, _user(kernel, "USR-3310"), {"category": "general", "text": "I was harassed after the team dinner.",
                                                       "idempotency_key": "t-harass-0123456789abcdef"})
    assert err.value.status == 409 and err.value.why["suggested_category"] == "posh"
    assert kernel.store.one("SELECT COUNT(*) AS n FROM grievance_feedback")["n"] == before


def test_reply_and_you_said_we_did_reach_the_receipt(kernel):
    from tools.seed_modules.grievance import REPLY_DEMO_KEY
    st = svc.status(kernel, svc._receipt_for(REPLY_DEMO_KEY))
    assert st["state"] == "replied" and st["reply"] and st["theme"] == "Workload and hours"
    assert st["actions"] and st["actions"][0]["theme"] == "workload"
    with pytest.raises(svc.GrievanceError):                  # a hidden theme cannot be answered publicly
        svc.post_action(kernel, _user(kernel, "USR-103"), {"theme": "team_culture", "note": "Did a thing."})


def test_ai_cannot_decide_a_route_only_matter(kernel):
    out = svc.submit(kernel, _user(kernel, "USR-3310"), {"category": "posh", "text": "Something happened.",
                                                         "idempotency_key": "t-ai-0123456789abcdef"})
    agent = Principal(id="agent:feedback_theme@v1", kind="agent", name="theme agent", on_behalf_of=kernel.principal("USR-103"))
    result = kernel.executor.submit(ProposedAction(action="posh.complaint", args={}, idem_key="ai-posh"), agent, None)
    assert result.outcome == "refused"
    item = kernel.queue.get(out["queue_id"])
    with pytest.raises(Exception):
        kernel.queue.decide(item["id"], agent, "approve", context_hash_seen=item["context_hash"])
    assert kernel.queue.get(item["id"])["status"] == "open"


def test_speak_up_requests_stay_out_of_the_access_log():
    import logging

    import apps.api.routes.grievance  # noqa: F401 - importing the routes installs the filter

    log = logging.getLogger("uvicorn.access")

    def kept(path):
        record = log.makeRecord(log.name, logging.INFO, "", 0, '%s - "%s %s HTTP/%s" %d', ("10.0.0.1:1", "POST", path, "1.1", 200), None)
        return bool(log.filter(record))

    assert not kept("/api/grievance/submit") and not kept("/api/grievance/status")
    assert kept("/api/intent")
