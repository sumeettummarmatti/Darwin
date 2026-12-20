"""Asking is not doing: a question in chat never starts a resignation or books leave."""
import pytest

import apps.api.routes.chat_answers  # noqa: F401  (registers the readers, as the server does)
from core import intents
from tests.conftest import settle


def _started(kernel):
    return {r["workflow"] for r in kernel.store.query("SELECT workflow FROM workflow_runs")} & {"exit", "leave"}


@pytest.mark.parametrize("text", ["If I resign, how long is my notice and can I leave early?", "Should I resign?", "I don't want to resign",
                                  "How do I apply for leave?", "Can I take leave during my notice?"])
def test_a_question_starts_nothing(kernel, text):
    before = _started(kernel)
    reply = intents.handle(kernel, "USR-3310", text)
    settle(kernel)
    assert reply["intent"] in ("helpdesk.answer", "exit.notice", "leave.how") and _started(kernel) == before


def test_a_plain_statement_still_starts_the_exit(kernel):
    assert intents.handle(kernel, "USR-3310", "I want to resign. My last day can be the end of next month.")["intent"] == "exit.resign"


def test_notice_is_worked_out_by_rule_for_the_person_asking(kernel):
    reply = intents.handle(kernel, "USR-3310", "What is the notice period?")
    grade = kernel.sor.person("EMP-3310")["attrs"]["grade"]
    expected = {"L1": 30, "L2": 30, "L3": 30, "L4": 60, "L5": 60, "L6": 90, "L7": 90}[grade]
    assert reply["tier"] == 0 and f"is {expected} days" in reply["reply"] and reply["citations"][0]["clause"].startswith("notice rules (NP-")
