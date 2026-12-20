"""Chat answers from the record: greetings, 'who am I', and joining status need no model and never hit the HR queue."""

from core import intents


def test_greeting_is_answered_without_a_model_or_a_queue_item(kernel):
    queued_before = kernel.store.one("SELECT COUNT(*) AS n FROM human_queue")["n"]   # module demo data leaves some
    r = intents.handle(kernel, "USR-4821", "hi")
    assert r["intent"] == "greeting" and r["tier"] == 0 and "Meera" in r["reply"]
    assert kernel.store.one("SELECT COUNT(*) AS n FROM human_queue")["n"] == queued_before


def test_who_am_i_comes_from_the_record(kernel):
    r = intents.handle(kernel, "USR-4821", "what is my name")
    assert r["intent"] == "self.profile" and "Meera Iyer" in r["reply"] and "Arjun Mehta" in r["reply"]


def test_joining_status_before_and_after_onboarding_starts(kernel):
    before = intents.handle(kernel, "USR-4821", "when is my latop issued")
    assert before["intent"] == "onboarding.status" and "hasn't started" in before["reply"]
    kernel.orchestrator.start("onboarding", subject_id="EMP-4821", principal=kernel.principal("USR-101"), channel="web", inputs={})
    after = intents.handle(kernel, "USR-4821", "when is my laptop issued")
    assert "Laptop:" in after["reply"] and after["run_id"]


def test_a_complaint_mentioning_my_manager_is_still_routed(kernel):
    r = intents.handle(kernel, "USR-3310", "my manager has been bullying me", anonymous=False)
    assert r["intent"] == "route_only" and r.get("queue_id")


def test_balance_still_answers_when_ai_helpdesk_is_paused(kernel):
    kernel.killswitch.set("workflow", "helpdesk", True, "kernel:circuit_breaker", "escalation rate crossed")
    r = intents.handle(kernel, "USR-3310", "How many casual leaves do I have?")
    assert "Your current balance" in r["reply"]
    paused = intents.handle(kernel, "USR-3310", "What documents do I need on day one?")
    assert "paused" in paused["reply"]


def test_repeating_a_leave_request_does_not_pretend_to_book_again(kernel):
    first = intents.handle(kernel, "USR-3310", "I need leave next Monday and Tuesday")
    assert first["reply"].startswith("Done.")
    left_after_first = kernel.sor.person("EMP-3310")["attrs"]["leave_balance"]["casual"]
    again = intents.handle(kernel, "USR-3310", "I need leave next Monday and Tuesday")
    assert "already have" in again["reply"] and f"{left_after_first:g} casual" in again["reply"]
    assert kernel.sor.person("EMP-3310")["attrs"]["leave_balance"]["casual"] == left_after_first


def test_balance_still_answers_when_ai_helpdesk_is_paused(kernel):
    kernel.killswitch.set("workflow", "helpdesk", True, "kernel:circuit_breaker", "escalation rate crossed")
    r = intents.handle(kernel, "USR-3310", "How many casual leaves do I have?")
    assert "Your current balance" in r["reply"]
    paused = intents.handle(kernel, "USR-3310", "What documents do I need on day one?")
    assert "paused" in paused["reply"]


def test_repeating_a_leave_request_does_not_pretend_to_book_again(kernel):
    first = intents.handle(kernel, "USR-3310", "I need leave next Monday and Tuesday")
    assert first["reply"].startswith("Done.")
    left_after_first = kernel.sor.person("EMP-3310")["attrs"]["leave_balance"]["casual"]
    again = intents.handle(kernel, "USR-3310", "I need leave next Monday and Tuesday")
    assert "already have" in again["reply"] and f"{left_after_first:g} casual" in again["reply"]
    assert kernel.sor.person("EMP-3310")["attrs"]["leave_balance"]["casual"] == left_after_first
