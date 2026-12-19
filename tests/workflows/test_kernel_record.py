"""Letters, succession and journeys go through the kernel: recorded once, and nothing is saved when it says no."""
import pytest

from apps.api.routes import _journey_service as journeys
from apps.api.routes import _kernel_record as record
from apps.api.routes import _letter_service as letters
from apps.api.routes import _succession_service as succession


def _user(kernel, user_id="USR-3310"):
    return next(u for u in kernel.users() if u["id"] == user_id)


def _events(kernel, event):
    return kernel.store.one("SELECT COUNT(*) AS n FROM lifecycle_events WHERE event=?", (event,))["n"]


def test_a_retry_after_a_lost_row_records_once_and_saves_the_row(kernel):
    letters.make(kernel, _user(kernel), "address")
    with kernel.store.tx() as conn:
        conn.execute("DELETE FROM hr_letters")                      # as if the server stopped before saving
    assert len(letters.make(kernel, _user(kernel), "address")["mine"]) == 1 and _events(kernel, "letter.made") == 1


def test_nothing_is_saved_when_the_kernel_refuses(kernel, monkeypatch):
    def no(*args):
        raise record.NotRecorded("Not saved: stopped")
    for module in (letters, succession, journeys):
        monkeypatch.setattr(module, "record_own", no)
    count = lambda t: kernel.store.one(f"SELECT COUNT(*) AS n FROM {t}")["n"]  # noqa: E731
    letters.page(kernel, _user(kernel))
    before = [count(t) for t in ("hr_letters", "successors", "journeys")]
    with pytest.raises(letters.LetterError):
        letters.make(kernel, _user(kernel), "address")
    with pytest.raises(succession.SuccessionError):
        succession.name(kernel, _user(kernel, "USR-103"), "EMP-2101", {"person_id": "EMP-2207", "ready": "now", "reason": "x"})
    with pytest.raises(journeys.JourneyError):
        journeys.start(kernel, _user(kernel), {"person_id": "EMP-3310", "template": "new_parent"})
    assert before == [count(t) for t in ("hr_letters", "successors", "journeys")]


def test_an_hr_partner_can_act_for_herself_but_gains_nobody_else(kernel):
    """Priya looks after Engineering, Product and Data, and sits in HR."""
    from apps.api.routes._kernel_record import acting, record_own

    priya = next(u for u in kernel.users() if u["id"] == "USR-101")
    record_own(kernel, priya, "attendance.in", {"place": "office"}, "test:priya:in")
    assert "HR" in acting(kernel, priya, "EMP-1101").org_units
    assert acting(kernel, priya, "EMP-1103").org_units == priya["org_units"]         # Deepa, also in HR
