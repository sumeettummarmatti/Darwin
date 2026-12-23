"""Who can see what: the access rules, shown for one person at a time. What a role opens is changed in the rbac rules file.
The HR head can give someone one of the roles that file lists as grantable, or take it back. Both are written to the history log."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends
from fastapi.responses import JSONResponse

from apps.api import auth
from apps.api.routes import kernel
from core.audit import AuditEntry

router = APIRouter(prefix="/api/access", tags=["access"])


def view(k: Any, user: dict[str, Any]) -> dict[str, Any] | None:
    """Every account with its roles and the pages the rules open for it. None when the viewer may not look."""
    rules = k.registry.pack("rbac", k.clock.today())
    full, pages = set(rules.tables["full_access_roles"]), list(rules.tables["page_roles"])
    if not full & set(user["roles"]):
        return None
    people = [{"id": u["id"], "name": u["name"], "title": u["title"], "roles": u["roles"], "role_labels": [auth.role_label(r) for r in u["roles"]],
               "full_access": bool(full & set(u["roles"])), "pages": {p: auth.page_access(u, p) for p in pages}} for u in k.users()]
    held = k.granted_roles()
    for p in people:
        p["granted"] = held.get(p["id"], [])
    return {"policy": rules.ref, "people": sorted(people, key=lambda p: p["name"]), "can_grant": may_grant(k, user),
            "grantable": [{"id": r, "label": auth.role_label(r), "lets": words} for r, words in rules.tables["grantable_roles"].items()]}


def may_grant(k: Any, user: dict[str, Any]) -> bool:
    return k.registry.reserved.classify("access.grant_role", "human", user["roles"]).outcome == "permit"


def change_role(k: Any, user: dict[str, Any], user_id: str, role: str, give: bool, reason: str) -> dict[str, Any] | JSONResponse:
    def refuse(message: str, status: int) -> JSONResponse:
        k.audit.append(AuditEntry(actor=f"human:{user['id']}", action="access.grant_role", kind="reserved", outcome="refused",
                                  inputs={"person": user_id, "role": role, "give": give}, detail={"reason": message}))
        return JSONResponse({"error": message}, status_code=status)

    rules = k.registry.pack("rbac", k.clock.today())
    if not may_grant(k, user):
        return refuse("Only the HR head can change someone's roles.", 403)
    person = next((u for u in k.users() if u["id"] == user_id), None)
    if person is None:
        return refuse("This person has no sign-in yet.", 404)
    if user_id == user["id"]:
        return refuse("You can't change your own roles.", 403)
    if not rules.evaluate({"role": "hr_head", "grant": role}).outputs.get("role_grantable"):
        return refuse("That role can't be given on screen.", 422)
    if len(reason) < 5:
        return refuse("Say why, in a few words.", 422)
    if give and role in person["roles"]:
        return refuse(f"{person['name']} already has this role.", 409)
    if not give and role not in k.granted_roles().get(user_id, []):
        return refuse("This role came with the job, so it can't be taken back here.", 409)
    k.sor.event(user_id, "access.role_granted" if give else "access.role_removed", {"role": role, "reason": reason}, f"human:{user['id']}")
    k.audit.append(AuditEntry(actor=f"human:{user['id']}", action="access.grant_role", kind="reserved", outcome="ok", policy_versions=[rules.ref],
                              inputs={"person": user_id, "role": role, "give": give}, detail={"reason": reason}))
    return view(k, user)


@router.post("/roles")
def roles(body: dict[str, Any] = Body(...), user: dict = Depends(auth.current_user)) -> Any:
    return change_role(kernel(), user, str(body.get("person", "")), str(body.get("role", "")), bool(body.get("give")), str(body.get("reason", "")).strip())


@router.get("")
def show(user: dict = Depends(auth.current_user)) -> Any:
    return view(kernel(), user) or JSONResponse({"error": "Only the HR head and HR business partners can see who has access to what."}, status_code=403)
