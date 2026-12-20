"""The working day is India's, while every timestamp stays in UTC."""

from datetime import datetime, timezone

import pytest

from core.clock import Clock


@pytest.mark.parametrize("utc, day", [
    ("2026-12-19T18:29:00", "2026-12-19"),       # 11:59 pm in India
    ("2026-12-19T18:30:00", "2026-12-20"),       # midnight in India, still the 19th in UTC
    ("2026-12-19T23:59:00", "2026-12-20"),       # 5:29 am in India
    ("2026-12-20T00:00:00", "2026-12-20"),
])
def test_today_is_the_day_in_india(monkeypatch, utc, day):
    now = datetime.fromisoformat(utc).replace(tzinfo=timezone.utc)
    monkeypatch.setattr(Clock, "now", lambda self: now)
    clock = Clock(store=None)
    assert clock.today() == day
    assert clock.now_iso().endswith("+00:00")
