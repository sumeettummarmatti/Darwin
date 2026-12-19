"""Helpdesk demo data. SYNTHETIC. One ticket waiting for IT, one answered and scored."""
from __future__ import annotations

from typing import Any


def seed(kernel: Any) -> dict[str, Any]:
    from apps.api.routes import _ticket_service as svc

    users = {u["id"]: u for u in kernel.users()}
    svc.open_ticket(kernel, users["USR-2207"], {"topic": "it", "title": "Second monitor flickers", "text": "It goes black every few minutes. The cable is fine.", "idempotency_key": "seed-1"})
    svc.open_ticket(kernel, users["USR-3310"], {"topic": "documents", "title": "Address proof letter", "text": "My bank needs a letter with my office address.", "idempotency_key": "seed-2"})
    done = svc.page(kernel, users["USR-3310"])["mine"][0]["id"]
    svc.move(kernel, users["USR-113"], done, {"move": "close", "text": "The letter is in your documents. Tell me if the bank wants a stamp."})
    svc.move(kernel, users["USR-3310"], done, {"move": "score", "score": 5})
    return {"tickets": 2}
