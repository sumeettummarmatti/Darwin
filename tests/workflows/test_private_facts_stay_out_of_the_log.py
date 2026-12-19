"""The history log is read by Legal, Finance, Ethics and the DPO. It must never hold what a private page promises to hide.

Every test reads the whole log, not only the module's own entries.
"""
from apps.api.routes import _journey_service as journeys
from apps.api.routes import _pay_review_service as pay_review
from apps.api.routes import _payroll_service as payroll
from apps.api.routes import _succession_service as succession
from apps.api.routes._own_records import everything_about
from tests.conftest import settle


def _user(kernel, user_id):
    return next(u for u in kernel.users() if u["id"] == user_id)


def _log_since(kernel, seq):
    return str(kernel.store.query("SELECT * FROM audit WHERE seq > ?", (seq,)))


def _now(kernel):
    return kernel.store.one("SELECT MAX(seq) AS n FROM audit")["n"]


def test_a_private_journey(kernel):
    seq = _now(kernel)
    journeys.start(kernel, _user(kernel, "USR-3310"), {"person_id": "EMP-3310", "template": "new_parent"})
    log = _log_since(kernel, seq)
    assert "new_parent" not in log and "hr.self.record_event" in log and "policy.evaluate.journeys" in log


def test_a_successor(kernel):
    seq = _now(kernel)
    succession.name(kernel, _user(kernel, "USR-103"), "EMP-2101", {"person_id": "EMP-2207", "ready": "now", "reason": "Calm in the fares outage"})
    log = _log_since(kernel, seq)
    assert "fares outage" not in log and "EMP-2207" not in log and "succession.changed" in log


def test_a_raise(kernel):
    rohan, seq = _user(kernel, "USR-111"), _now(kernel)
    person = next(t for t in pay_review.page(kernel, rohan)["team"] if t["eligible"])
    pay_review.send(kernel, rohan, [{"person_id": person["person_id"], "raise_pct": 17, "reason": "Took on the platform team"}])
    for who in ("USR-103", "USR-104"):
        settle(kernel)
        item = next(i for i in kernel.queue.list("open") if i["action"] == "comp.budget_approve" and "Rohan" in i["question"])
        kernel.decide(item["id"], who, "approve", context_hash=item["context_hash"])
    settle(kernel)
    new = pay_review.page(kernel, rohan)["review"]["lines"][0]["new_basic"]
    log = _log_since(kernel, seq)
    assert payroll.basic_on(kernel, person["person_id"], "2099-01-01") == new
    assert "platform team" not in log and str(new) not in log and person["person_id"] not in log


def test_a_tax_choice(kernel):
    seq = _now(kernel)
    payroll.declare(kernel, _user(kernel, "USR-3310"), {"regime": "old", payroll.DECLARED[0]: 71234})
    assert "71234" not in _log_since(kernel, seq) and payroll.declaration(kernel, "EMP-3310")[payroll.DECLARED[0]] == 71234


def test_a_review_that_could_not_start_can_be_sent_again(kernel, monkeypatch):
    rohan = _user(kernel, "USR-111")
    person = next(t for t in pay_review.page(kernel, rohan)["team"] if t["eligible"])
    raises = [{"person_id": person["person_id"], "raise_pct": person["low"]}]
    start = kernel.orchestrator.start
    monkeypatch.setattr(kernel.orchestrator, "start", lambda *a, **kw: 1 / 0)
    try:
        pay_review.send(kernel, rohan, raises)
    except ZeroDivisionError:
        pass
    assert pay_review.page(kernel, rohan)["review"] is None
    monkeypatch.setattr(kernel.orchestrator, "start", start)
    assert pay_review.send(kernel, rohan, raises)["review"]["run_id"]


def test_an_access_request_covers_the_everyday_pages(kernel):
    answer = everything_about(kernel, "EMP-3310")
    assert {"journeys", "tickets", "expense_claims", "one_to_one_lines", "development_goals", "payslips"} <= set(answer["records"])
    assert "successor" not in str(answer["records"]) and answer["not_included"]
