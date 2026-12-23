"""Shared fixtures. Every test gets a fresh, seeded kernel in its own temp directory."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from core.clock import Clock
from core.kernel import Kernel
from tools.seed import seed


@pytest.fixture(autouse=True)
def _offline_models(monkeypatch):
    """Tests never call a real provider, even if a GROQ_API_KEY sits in .env."""
    monkeypatch.setenv("SETU_MODEL_PROFILE", "sim")


def start_clock_at(monkeypatch, at: datetime) -> None:
    """Run as if the machine's clock read ``at``. Time still passes, and the demo clock can still be moved."""
    began = datetime.now(timezone.utc)
    monkeypatch.setattr(Clock, "now", lambda self: (at + (datetime.now(timezone.utc) - began)).replace(microsecond=0) + self.offset())


@pytest.fixture(autouse=True)
def fixed_day(monkeypatch):
    """Monday 21 December 2026, 10:30 in India, whatever day the tests run. test_dates.py covers other days."""
    start_clock_at(monkeypatch, datetime(2026, 12, 21, 5, 0, tzinfo=timezone.utc))


@pytest.fixture
def kernel(tmp_path, monkeypatch):
    monkeypatch.setenv("SETU_VAR", str(tmp_path))
    k = Kernel(tmp_path / "setu.db", tmp_path / "mocks.db")
    seed(k)
    yield k
    k.store.close()


def settle(k: Kernel, rounds: int = 30) -> None:
    """Tick the orchestrator until nothing moves (no background thread in tests)."""
    for _ in range(rounds):
        if k.orchestrator.tick() == 0:
            return


def decide_open(k: Kernel, *, kind: str | None = None, action: str | None = None, user: str, decision: str = "approve",
                values: dict | None = None, run_id: str | None = None) -> dict:
    items = [i for i in k.queue.list("open") if (kind is None or i["kind"] == kind) and (action is None or i["action"] == action)
             and (run_id is None or i["run_id"] == run_id)]
    assert items, f"no open queue item kind={kind} action={action}"
    item = items[0]
    return k.decide(item["id"], user, decision, context_hash=item["context_hash"], values=values or {})


@pytest.fixture(autouse=True)
def no_real_mail(monkeypatch):
    """A developer's own mail settings must never make a test send anything."""
    from mocks import signin_mail
    for name in signin_mail.NAMES:
        monkeypatch.delenv(name, raising=False)
