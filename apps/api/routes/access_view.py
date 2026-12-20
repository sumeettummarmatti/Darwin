"""Who can see what: the access rules, shown for one person at a time. Read only; access is changed in the rbac rules file."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from apps.api import auth
from apps.api.routes import kernel

router = APIRouter(prefix="/api/access", tags=["access"])


def view(k: Any, user: dict[str, Any]) -> dict[str, Any] | None:
    """Every account with its roles and the pages the rules open for it. None when the viewer may not look."""
    rules = k.registry.pack("rbac", k.clock.today())
    full, pages = set(rules.tables["full_access_roles"]), list(rules.tables["page_roles"])
    if not full & set(user["roles"]):
        return None
    people = [{"id": u["id"], "name": u["name"], "title": u["title"], "roles": u["roles"], "role_labels": [auth.role_label(r) for r in u["roles"]],
               "full_access": bool(full & set(u["roles"])), "pages": {p: auth.page_access(u, p) for p in pages}} for u in k.users()]
    return {"policy": rules.ref, "people": sorted(people, key=lambda p: p["name"])}


@router.get("")
def show(user: dict = Depends(auth.current_user)) -> Any:
    return view(kernel(), user) or JSONResponse({"error": "Only the HR head and HR business partners can see who has access to what."}, status_code=403)
