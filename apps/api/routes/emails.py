"""Every email sent, for whoever may read the history log. Who, when and what about: never the words inside."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from apps.api.auth import AccessRefused, current_user, page_access
from apps.api.routes import kernel

router = APIRouter(prefix="/api/emails", tags=["emails"])
NEWEST = 200


def _who(names: dict[str, str], to: str) -> str:
    """An outside person's address is kept in the vault, so only its stand-in code reaches the mail system."""
    return "Someone outside the company" if to.startswith("tok_") else names.get(to, to)


@router.get("")
def emails(user: dict = Depends(current_user)) -> dict[str, Any]:
    if not page_access(user, "audit")["allowed"]:
        raise AccessRefused(403, "Sent emails are for those who may read the history log.")
    k = kernel()
    names = {u["id"]: u["name"] for u in k.users()}
    sent = [{"id": r["id"], "to": _who(names, str(r["data"].get("to") or "")), "about": r["data"].get("subject"), "at": r["created_at"], "reference": r["reference"]}
            for r in k.mocks.records(system="mail", limit=NEWEST)]
    return {"emails": sent, "newest": NEWEST}
