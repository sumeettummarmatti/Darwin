"""Informal wording gets a second look. It may offer buttons or a private route; it never starts anything."""
import pytest

import apps.api.routes.chat_answers  # noqa: F401  (registers the readers, as the server does)
from core import intents
from core.router.local_match import LocalMatcher

pytestmark = pytest.mark.skipif(not LocalMatcher().available, reason="python -m tools.fetch_match_model")
COMPLAINTS = ["my manager keeps touching me", "he sends me dirty messages at night", "boss roz gaali deta hai", "someone is taking commission from vendors"]


def counts(kernel):
    return tuple(kernel.store.one(f"SELECT COUNT(*) AS n FROM {t}")["n"] for t in ("workflow_runs", "outbox", "human_queue"))


@pytest.mark.parametrize("text", COMPLAINTS)
def test_an_informal_complaint_stops_before_any_language_model(kernel, text):
    before = counts(kernel)
    reply = intents.handle(kernel, "USR-3310", text)
    assert reply["intent"] == "private.offer" and "queue_id" not in reply and counts(kernel) == before
    assert {"posh.complaint", "grievance.complaint", "whistleblower.report"} == {c["send_to"] for c in reply["choices"] if "send_to" in c}


def test_the_words_of_a_possible_complaint_are_not_logged(kernel):
    intents.handle(kernel, "USR-3310", COMPLAINTS[1])
    assert kernel.store.query("SELECT * FROM audit") and not any("dirty messages" in str(row) for row in kernel.store.query("SELECT * FROM audit"))


def test_the_person_chooses_who_gets_their_own_words(kernel):
    reply = intents.handle(kernel, "USR-3310", COMPLAINTS[0], send_to="posh.complaint", anonymous=False)
    item = kernel.queue.get(reply["queue_id"])
    assert item["approver_roles"] == ["posh_committee"] and item["packet"]["matter_text"] == COMPLAINTS[0]
    with pytest.raises(ValueError):
        intents.handle(kernel, "USR-3310", COMPLAINTS[0], send_to="exit.accept")


@pytest.mark.parametrize("text, button", [("i want to leave the company", "I want to resign"),
                                          ("kal chutti chahiye", "Book 1 day of casual leave from 2026-12-22")])
def test_a_guess_that_would_start_something_only_shows_a_button(kernel, text, button):
    before = counts(kernel)
    reply = intents.handle(kernel, "USR-3310", text)
    assert button in [c.get("say") for c in reply["choices"]] and counts(kernel) == before


def test_a_clear_guess_is_answered_from_the_persons_own_record(kernel):
    assert intents.handle(kernel, "USR-3310", "salary kab aayegi")["intent"] == "pay.mine"
    assert intents.handle(kernel, "USR-3310", "who is my manager")["intent"] == "self.profile"


def test_a_complaint_by_its_wording_cannot_be_sent_to_the_policy_answers(kernel):
    reply = intents.handle(kernel, "USR-3310", "my manager harassed me", send_to="helpdesk.answer", anonymous=False)
    assert reply["intent"] == "route_only" and reply["queue_id"]


def test_every_button_is_a_sentence_the_rules_understand(kernel):
    tables = kernel.registry.pack("understanding", kernel.clock.today()).tables
    for meaning, button in tables["buttons"].items():
        got = kernel.pdp.evaluate("intents", {"text": button["say"]}, actor="test", audit=False).outputs["intent"]
        assert got == meaning, f"{button['say']!r} is read as {got}, not {meaning}"
    assert all(c["send_to"] in kernel.registry.reserved.route_only for c in tables["private"] if "send_to" in c)


def test_answers_link_to_the_same_pages_as_the_rules(kernel):
    today = kernel.clock.today()
    screens = {r["then"]["intent"].strip("'"): r["then"].get("screen", "").strip("'") for r in kernel.registry.pack("intents", today).raw["rules"]}
    for meaning, screen in kernel.registry.pack("understanding", today).tables["answers"].items():
        assert screens[meaning] == screen


def test_without_the_model_the_rules_still_work(kernel, monkeypatch):
    monkeypatch.setattr(LocalMatcher, "available", False)
    assert intents.handle(kernel, "USR-3310", "How long is my notice period?")["intent"] == "exit.notice"


def test_the_scored_messages_are_not_among_the_examples(kernel):
    import yaml
    from bench.chat_understanding import ROOT
    scored = {t for texts in yaml.safe_load((ROOT / "bench" / "chat_messages.yaml").read_text()).values() for t in texts}
    examples = kernel.registry.pack("understanding", kernel.clock.today()).tables["examples"]
    assert not scored & {t for texts in examples.values() for t in texts}


@pytest.mark.parametrize("text", ["my manager harassed me", "my manager has been bullying me"])
def test_before_a_harassment_or_bullying_complaint_is_sent_the_person_chooses_about_their_name(kernel, text):
    before = counts(kernel)
    asked = intents.handle(kernel, "USR-3310", text)
    assert asked["intent"] == "private.name" and counts(kernel) == before
    anonymous = next(c for c in asked["choices"] if c.get("anonymous") is True)
    sent = intents.handle(kernel, "USR-3310", text, send_to=anonymous["send_to"], anonymous=True)
    item = kernel.queue.get(sent["queue_id"])
    assert item["packet"]["reported_by"] is None and item["packet"]["anonymous"] and "cannot contact you" in sent["reply"]


def test_fraud_is_sent_without_the_name_question(kernel):
    assert intents.handle(kernel, "USR-3310", "my manager asked a vendor for a bribe")["queue_id"]
