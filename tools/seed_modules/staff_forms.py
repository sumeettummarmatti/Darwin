"""Forms demo data. SYNTHETIC. Two forms HR has published: one the manager approves, one that goes straight to a team."""
from __future__ import annotations

from typing import Any


def seed(kernel: Any) -> dict[str, Any]:
    from apps.api.routes import _forms_service as svc

    deepa = next(u for u in kernel.users() if u["id"] == "USR-103")
    svc.make(kernel, deepa, {"title": "Ask for equipment", "approver": "manager", "team": "it_lead", "questions": [
        {"label": "What do you need?", "kind": "choice", "choices": ["Second screen", "Headset", "Standing desk", "Something else"], "needed": True},
        {"label": "What will you use it for?", "kind": "long", "needed": True}, {"label": "When do you need it by?", "kind": "date"}]})
    svc.make(kernel, deepa, {"title": "Bring a visitor to the office", "approver": "none", "team": "admin_ops", "questions": [
        {"label": "Visitor's name", "kind": "text", "needed": True}, {"label": "Which day?", "kind": "date", "needed": True}, {"label": "Do they need parking?", "kind": "yesno"}]})
    return {"forms": 2}
