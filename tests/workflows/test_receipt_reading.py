"""Reading a picture of a bill fills the form. It must never put a wrong amount there, and it claims nothing."""
import base64
from pathlib import Path

import httpx
import pytest

from apps.api.routes import _expense_service as svc
from apps.api.routes import _receipt_text as receipt_text

USER = {"id": "USR-3310", "person_id": "EMP-3310"}
BILL = Path(__file__).resolve().parents[1] / "fixtures" / "bill.png"
BODY = {"name": "bill.png", "kind": "image/png", "data": base64.b64encode(BILL.read_bytes()).decode()}


@pytest.mark.parametrize("text, amount, tax", [
    ("Cafe Coffee\nSub Total 500.00\nCGST 2.5% 12.50\nSGST 2.5% 12.50\nGrand Total 525.00", 525, 25),
    ("TAX INVOICE 1234\nHotel Sea View\nGST No 29ABCDE1234F1Z5\nTotal Items 3\nTotal Rs. 2,360.00", 2360, None),
    ("Taxi\nFare 410.00\nGST 5%\nTotal: 430.50", 430.5, None), ("Shop\nTotal before tax 100.00\nIGST @ 18% 18.00\nTotal 118.00", 118, 18),
    ("Amount Due\n1,250.00", 1250, None), ("Shop\nPhone 9876543210\nThank you", None, None), ("Total 50.00\nGST 90.00", 50, None),
])
def test_the_amount_is_the_final_total_and_tax_is_never_a_rate_or_a_bill_number(text, amount, tax):
    found = receipt_text.fields(text)
    assert (found["amount"], found["tax"]) == (amount, tax)


@pytest.mark.parametrize("text, day", [("18/12/2026", "2026-12-18"), ("Dt 5-1-27", "2027-01-05"), ("18 Dec 2026", "2026-12-18"), ("2026-12-18", "2026-12-18"), ("31/02/2026", None)])
def test_dates_put_the_day_first(text, day):
    assert receipt_text.fields(text)["day"] == day


@pytest.mark.skipif(not receipt_text.installed(), reason="Tesseract is not installed")
def test_a_picture_is_read_on_this_server(kernel, monkeypatch):
    monkeypatch.setattr(httpx, "post", lambda *a, **k: pytest.fail("nothing may leave the server"))
    found = svc.read_receipt(kernel, USER, BODY)["fields"]
    assert found == {"merchant": "Sea Breeze Cafe", "day": "2026-12-18", "amount": 525.0, "currency": "INR", "tax": 25.0}
    entry = [r for r in kernel.store.query("SELECT * FROM audit") if r["action"] == "expenses.receipt_read"][-1]
    assert "Sea Breeze" not in str(entry) and "525" not in str(entry["inputs"])


def test_without_a_configured_model_the_ai_reader_is_off(kernel, monkeypatch):
    monkeypatch.delenv("SETU_VISION_API_KEY", raising=False)
    assert kernel.router.reads_pictures is False
    with pytest.raises(svc.ExpenseError, match="isn't set up"):
        svc.read_receipt(kernel, USER, BODY, with_ai=True)


@pytest.mark.parametrize("answer, amount", [('{"merchant": "Cafe", "day": "2026-12-18", "amount": 525, "currency": "INR", "tax": 25}', 525), ('{"amount": "lots", "merchant": "Cafe"}', None)])
def test_the_ai_reader_is_metered_and_its_answer_is_checked(kernel, monkeypatch, answer, amount):
    for name, value in {"BASE_URL": "https://pictures.invalid/v1", "MODEL": "test-model", "API_KEY": "test"}.items():
        monkeypatch.setenv(f"SETU_VISION_{name}", value)
    reply = {"choices": [{"message": {"content": answer}}], "usage": {"prompt_tokens": 1000, "completion_tokens": 50}}
    monkeypatch.setattr(httpx, "post", lambda url, **k: httpx.Response(200, json=reply, request=httpx.Request("POST", url)))
    assert svc.read_receipt(kernel, USER, BODY, with_ai=True)["fields"]["amount"] == amount
    call = kernel.store.query("SELECT * FROM model_calls")[-1]
    assert call["inr"] > 0 and BODY["data"][:60] not in call["outbound_payload"]


def test_a_provider_that_fails_leaves_the_person_to_type(kernel, monkeypatch):
    for name, value in {"BASE_URL": "https://pictures.invalid/v1", "MODEL": "test-model", "API_KEY": "test"}.items():
        monkeypatch.setenv(f"SETU_VISION_{name}", value)
    monkeypatch.setattr(httpx, "post", lambda url, **k: httpx.Response(404, request=httpx.Request("POST", url)))
    with pytest.raises(svc.ExpenseError):
        svc.read_receipt(kernel, USER, BODY, with_ai=True)


def test_tax_must_be_smaller_than_the_amount(kernel):
    with pytest.raises(svc.ExpenseError, match="smaller"):
        svc.check_line(kernel, USER, {"category": "meals", "day": kernel.clock.today(), "amount": 100, "currency": "INR", "tax_amount": 100})
