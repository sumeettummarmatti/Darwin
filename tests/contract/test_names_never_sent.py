"""No colleague's real name reaches a model, and a recruiter sees the refusal for someone who never applied."""

import json

from tests.conftest import settle


def test_the_welcome_draft_masks_every_name_and_the_email_gets_them_back(kernel):
    run_id = kernel.orchestrator.start("onboarding", subject_id="EMP-6001", principal=kernel.principal("USR-103"), inputs={})
    settle(kernel)
    person = kernel.sor.person("EMP-6001")
    names = [person["display_name"], person["attrs"]["manager_name"], person["attrs"]["buddy_name"]]
    sent = kernel.store.query("SELECT outbound_payload FROM model_calls WHERE run_id=? AND skill LIKE 'onboarding.welcome_draft%'", (run_id,))
    assert sent and all(names)
    for row in sent:
        assert not [n for n in names if n in json.dumps(json.loads(row["outbound_payload"]), ensure_ascii=False)]
    draft = next(s for s in kernel.orchestrator.steps(run_id).values() if (s["outputs"] or {}).get("body"))
    assert names[1] in draft["outputs"]["body"] and "«" not in draft["outputs"]["body"]


def test_no_seeded_model_call_carries_an_employees_full_name(kernel):
    names = {r["display_name"] for r in kernel.store.query("SELECT display_name FROM people WHERE kind='employee'")}
    for row in kernel.store.query("SELECT skill, outbound_payload FROM model_calls"):
        text = json.dumps(json.loads(row["outbound_payload"]), ensure_ascii=False)
        assert not [n for n in names if n and n in text], row["skill"]


def test_the_step_itself_says_the_ai_was_refused(kernel):
    kernel.orchestrator.start("sourcing", subject_id=None, principal=kernel.principal("USR-110"), inputs={})
    settle(kernel)
    pointer = kernel.store.one("SELECT id FROM people WHERE processing_mode='pointer_only'")["id"]
    before = kernel.store.one("SELECT COUNT(*) AS n FROM model_calls")["n"]
    run_id = kernel.orchestrator.start("sourcing_assess", subject_id=pointer, principal=kernel.principal("USR-110"), inputs={})
    settle(kernel)
    assert "refused" in {s["status"] for s in kernel.orchestrator.steps(run_id).values()}
    assert kernel.store.one("SELECT COUNT(*) AS n FROM model_calls")["n"] == before
