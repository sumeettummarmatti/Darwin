"""Automations made by clicking: the same checks as any workflow, one run per event, and no way to reach private data."""
import shutil

import pytest
import yaml

from apps.api import background, workflow_files
from apps.api.routes import _automation_service as svc
from core import config
from tests.conftest import settle

DEEPA, PRIYA = "USR-103", "USR-101"
CLICKED = {"name": "Trip kit", "event": "trip.approved", "steps": [{"kind": "ticket", "words": "Lend a travel router"}, {"kind": "message", "words": "Please plan cover for the trip."},
                                                                 {"kind": "task", "words": "Book the airport cab", "team": "admin_ops"}]}


@pytest.fixture
def k(kernel, tmp_path, monkeypatch):
    """A kernel whose workflow folder is a copy, so nothing is written into the repository."""
    root = tmp_path / "root"
    root.mkdir()
    for folder in ("policies", "skills", "connectors", "config", "data"):
        if (config.ROOT / folder).exists():
            (root / folder).symlink_to(config.ROOT / folder)
    shutil.copytree(config.ROOT / "workflows", root / "workflows")
    monkeypatch.setattr(config, "ROOT", root)
    return kernel


def _user(kernel, user_id):
    return next(u for u in kernel.users() if u["id"] == user_id)


def _make(k, **changes):
    return svc.make(k, _user(k, DEEPA), {**CLICKED, **changes})["automations"][0]


def _event(k, event="trip.approved", person="EMP-3310"):
    k.sor.event(person, event, {}, "test")


def _tickets(k):
    return [c for c in k.mocks.call_log() if c["system"] == "tickets" and c["action" if "action" in c else "op"] == "open_ticket" and c["outcome"] == "ok"]


def test_one_event_gives_one_run_however_often_it_is_looked_at(k):
    made, before = _make(k), len(_tickets(k))
    _event(k)
    for _ in range(3):
        background.tick(k)
        settle(k)
    shown = svc.page(k, _user(k, DEEPA))["automations"][0]
    assert shown["runs"] == 1 and len(_tickets(k)) == before + 1
    assert any(i["title"] == "Book the airport cab" and i["approver_roles"] == ["admin_ops"] for i in k.queue.list("open"))
    with k.store.tx() as conn:                                            # a crash before the place was saved
        conn.execute("UPDATE automations SET last_seq=last_seq-1 WHERE id=?", (made["id"],))
    background.tick(k)
    settle(k)
    assert len(_tickets(k)) == before + 1


def test_it_starts_only_for_its_event_and_only_while_on(k):
    _event(k)                                                             # before it was made
    made = _make(k)
    _event(k, "expense.approved")
    assert svc.start_due(k) == 0
    svc.switch(k, _user(k, DEEPA), made["id"], False)
    _event(k)
    svc.switch(k, _user(k, DEEPA), made["id"], True)
    assert svc.start_due(k) == 0
    _event(k)
    assert svc.start_due(k) == 1


def test_it_is_an_ordinary_workflow_that_passes_the_ordinary_checks(k):
    shown = svc.check(k, _user(k, DEEPA), CLICKED)
    assert shown["ok"] and not svc.page(k, _user(k, DEEPA))["automations"]            # checking saves nothing
    steps = yaml.safe_load(shown["yaml"])["steps"]
    assert all("idempotency_key" in s for s in steps if "connector" in s)
    grabbing = shown["yaml"].replace("action: send", "action: accept_resignation").replace("connector: mail", "connector: hr.record")
    assert not workflow_files.check(k, grabbing)[1]["ok"]


@pytest.mark.parametrize("change, says", [({"event": "performance.final_rating"}, "what starts it"), ({"steps": []}, "one to four"), ({"name": "x"}, "four to forty"),
                                          ({"steps": [{"kind": "message", "words": "Pay is {{subject.ctc}}"}]}, "plain words"),
                                          ({"steps": [{"kind": "approve", "words": "Approve their leave"}]}, "from the list")])
def test_what_is_refused(k, change, says):
    with pytest.raises(svc.AutomationError, match=says):
        _make(k, **change)


def test_only_the_hr_head(k):
    for act in (lambda u: svc.page(k, u), lambda u: svc.make(k, u, CLICKED)):
        with pytest.raises(svc.AutomationError, match="Only the HR head"):
            act(_user(k, PRIYA))


def test_words_with_quotes_and_colons_stay_words(k):
    words = 'Ask: "is the visa ready?" - yes: no # maybe'
    made = _make(k, steps=[{"kind": "message", "words": words}])
    assert k.registry.workflow(made["id"]).steps[0].args["body"] == words


def test_a_failing_job_does_not_stop_the_next_one(k, monkeypatch):
    from apps.api.routes import _dashboard_service
    def send_due(_):
        raise RuntimeError("no")
    monkeypatch.setattr(_dashboard_service, "send_due", send_due)
    _make(k)
    _event(k)
    background.tick(k)
    assert svc.page(k, _user(k, DEEPA))["automations"][0]["runs"] == 1


def test_systems_show_what_each_may_do(k):
    systems = {s["name"]: s for s in svc.page(k, _user(k, DEEPA))["systems"]}
    assert "onboarding" in systems["it.ticketing"]["used_by"] and any(a["undo"] == "close_ticket" for a in systems["it.ticketing"]["actions"])


def test_every_ready_made_automation_passes_the_ordinary_checks(k):
    hr_head = _user(k, "USR-103")
    ready = svc.page(k, hr_head)["ready_made"]
    assert len(ready) >= 5
    for automation in ready:
        assert svc.check(k, hr_head, automation)["ok"], automation["name"]


def test_it_can_be_kept_to_one_department_and_to_nothing_private(k):
    _make(k, only_for={"department": ["SALES"]})
    _event(k)                                                             # Rahul is in Engineering
    background.tick(k)
    settle(k)
    shown = svc.page(k, _user(k, DEEPA))["automations"][0]
    assert shown["runs"] == 0 and shown["only_for"] == "Sales"
    for private in ("education_tier", "gender", "age"):
        with pytest.raises(svc.AutomationError, match="nothing else about a person"):
            _make(k, name=f"By {private}", only_for={private: ["1"]})


def test_trying_it_changes_nothing(k):
    before = (len(k.mocks.call_log()), k.store.one("SELECT COUNT(*) AS n FROM workflow_runs")["n"])
    tried = svc.try_out(k, _user(k, DEEPA), {**CLICKED, "only_for": {"department": ["ENG"]}, "person_id": "EMP-3310"})
    assert tried["starts"] and [s["to"] for s in tried["steps"]] == ["IT", "Rohan Das", "Office and travel"]
    assert not svc.try_out(k, _user(k, DEEPA), {**CLICKED, "only_for": {"department": ["SALES"]}, "person_id": "EMP-3310"})["starts"]
    assert (len(k.mocks.call_log()), k.store.one("SELECT COUNT(*) AS n FROM workflow_runs")["n"]) == before
    assert not svc.page(k, _user(k, DEEPA))["automations"]
