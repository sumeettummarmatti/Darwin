"""The demo data must load on any day. It once failed from 22 December to 5 January, because a new version of the chat
wording made an earlier settlement look out of date."""
from datetime import datetime, timezone

import pytest

from core.kernel import Kernel
from tests.conftest import seed, start_clock_at


@pytest.mark.parametrize("at", ["2026-12-25T06:00", "2026-12-31T18:45", "2027-01-04T06:00", "2027-01-07T19:30", "2027-01-08T05:00", "2027-02-27T06:00"])
def test_the_demo_data_loads_on_this_day(at, tmp_path, monkeypatch):
    start_clock_at(monkeypatch, datetime.fromisoformat(at).replace(tzinfo=timezone.utc))
    monkeypatch.setenv("SETU_VAR", str(tmp_path))
    kernel = Kernel(tmp_path / "setu.db", tmp_path / "mocks.db")
    seed(kernel)
    assert kernel.audit.verify()["ok"]
    kernel.store.close()
