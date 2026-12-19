"""Tax proofs: declared amounts count until January, then only checked ones; papers and amounts stay private."""
import base64

import pytest

from apps.api.routes import _payroll_service as payroll
from apps.api.routes import _tax_proofs_service as svc
from core.queue import QueueError
from tests.conftest import settle

RAHUL, ROHAN, POOJA, DEEPA = "USR-3310", "USR-111", "USR-113", "USR-103"
PAPER = {"name": "rent.pdf", "kind": "application/pdf", "data": base64.b64encode(b"%PDF-1.4 demo rent").decode()}


def _user(kernel, user_id):
    return next(u for u in kernel.users() if u["id"] == user_id)


def _send(kernel, by=RAHUL, key="k", **body):
    out = svc.send(kernel, _user(kernel, by), {"kind": "rent", "amount": 98765, "file": PAPER, "idempotency_key": key, **body})
    settle(kernel)
    return out


def _decide(kernel, user_id=POOJA, decision="approve"):
    item = next(i for i in kernel.queue.list("open") if i["action"] == "payroll.proof_check")
    kernel.decide(item["id"], user_id, decision, context_hash=item["context_hash"], note="Opened it")
    settle(kernel)


def _to_january(kernel):
    while kernel.clock.today()[5:7] != "01":
        kernel.clock.advance(86400)


def _deductions(kernel):
    return payroll.mine(kernel, _user(kernel, RAHUL))["compare"]["old"]["deductions"]


def test_from_january_only_an_accepted_proof_counts(kernel):
    payroll.declare(kernel, _user(kernel, RAHUL), {"regime": "old", "savings": 50000, "rent": 120000})
    assert _deductions(kernel) == 170000
    _to_january(kernel)
    assert _deductions(kernel) == 0
    _send(kernel)
    assert _deductions(kernel) == 0
    _decide(kernel)
    assert _deductions(kernel) == 98765
    assert payroll._tax_facts(kernel, "EMP-3310", kernel.clock.today())["rent"] == 98765


def test_a_retry_sends_one_proof_and_one_turned_down_can_be_sent_again(kernel):
    for _ in range(3):
        out = _send(kernel)
    assert len(out["mine"]) == 1
    _decide(kernel, decision="reject")
    out = _send(kernel, key="k2", amount=90000)
    assert [p["state"] for p in out["mine"]] == ["waiting", "turned_down"]


def test_the_log_never_holds_the_amount(kernel):
    seq = kernel.store.one("SELECT MAX(seq) AS n FROM audit")["n"]
    _send(kernel)
    _decide(kernel)
    logged = str(kernel.store.query("SELECT * FROM audit WHERE seq > ?", (seq,)))
    assert "98765" not in logged and "rent.pdf" not in logged


def test_only_the_owner_and_the_checkers_open_a_paper(kernel):
    proof = _send(kernel)["mine"][0]["id"]
    for user_id in (RAHUL, POOJA, DEEPA):
        assert svc.file(kernel, _user(kernel, user_id), proof)[2].startswith(b"%PDF")
    with pytest.raises(payroll.PayrollError, match="no paper"):
        svc.file(kernel, _user(kernel, ROHAN), proof)
    assert svc.page(kernel, _user(kernel, ROHAN))["to_check"] == []


def test_nobody_checks_their_own_proof(kernel):
    _send(kernel, by=POOJA)
    with pytest.raises(QueueError):
        _decide(kernel)
    _decide(kernel, DEEPA)


@pytest.mark.parametrize("body, says", [({"file": {}}, "attach the paper"), ({"file": {**PAPER, "data": base64.b64encode(b"MZ bad").decode()}}, "not what its name"),
                                        ({"amount": "lots"}, "as a number"), ({"amount": "inf"}, "as a number"), ({"kind": "car"}, "Choose savings")])
def test_bad_proofs_are_refused(kernel, body, says):
    with pytest.raises(payroll.PayrollError, match=f"(?i){says}"):
        _send(kernel, **body)
