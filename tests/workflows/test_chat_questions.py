"""Asking is not doing: a question in chat never starts a resignation or books leave."""
import pytest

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
    assert reply["intent"] == "helpdesk.answer" and _started(kernel) == before


def test_a_plain_statement_still_starts_the_exit(kernel):
    assert intents.handle(kernel, "USR-3310", "I want to resign. My last day can be the end of next month.")["intent"] == "exit.resign"
