"""Sign-in for the console: demo accounts, one demo password, a signed session cookie.

Standard library only (hashlib, hmac, secrets). Accounts are the synthetic demo users in
data/seed/users.yaml. Every account shares one demo password, read from SETU_DEMO_PASSWORD
(default "demo1234") and kept only as a PBKDF2 hash. The session is a cookie carrying
"<user id>|<issued at>" plus an HMAC signature keyed by SETU_SESSION_SECRET (a random key per
process if unset, so a restart signs everyone out).

What the guard enforces on every /api/* route except PUBLIC_ROUTES:

* no valid session → 401;
* a `user_id` in the query or JSON body that is not the session user → 403 (the session wins);
* a route listed in the rbac pack's `route_roles` table that none of the user's roles may
  call → 403, naming the rule and pack version ("why can't I see this?").

Module routes (apps/api/routes/*.py) read the signed-in person with `Depends(current_user)`.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from typing import Any

from fastapi import Request

from core import org

COOKIE = "setu_session"
SESSION_TTL_S = 12 * 3600
DEFAULT_DEMO_PASSWORD = "demo1234"

# Routes anyone may call without signing in. "METHOD /path/template".
PUBLIC_ROUTES = {
    "GET /api/health",
    "GET /api/auth/accounts",      # the public part of bootstrap: who can sign in
    "GET /api/auth/me",            # answers "nobody" when signed out
    "POST /api/auth/login",
    "POST /api/auth/first-signin/code",       # a hire asks for a one-time code before they can sign in
    "POST /api/auth/first-signin/password",   # ...and uses it to set their password
    "GET /api/demo/inbox",                    # demo mode only: stands in for a hire's own mailbox
    "POST /api/auth/logout",
    # The Teams bot endpoint. Teams and the Bot Framework Emulator cannot carry a browser session, so
    # this route checks its own shared secret (SETU_TEAMS_SECRET) instead and refuses when it is unset
    # or wrong. It acts only for Teams users linked in data/seed/teams_users.yaml. See docs/TEAMS.md.
    "POST /api/teams/messages",
    # Another system proves itself with a key made by the HR head (X-Api-Key). Totals only. See _outside_service.py.
    "GET /api/outside/read/{what}",
}

_PBKDF2_ROUNDS = 120_000
_SALT = os.urandom(16)


def _hash(password: str) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", password.encode(), _SALT, _PBKDF2_ROUNDS)


_DEMO_PASSWORD_HASH = _hash(os.environ.get("SETU_DEMO_PASSWORD") or DEFAULT_DEMO_PASSWORD)
_SECRET = (os.environ.get("SETU_SESSION_SECRET") or secrets.token_hex(32)).encode()


class AccessRefused(Exception):
    """Raised by the guard; the server turns it into {"error": ..., "why": ...} with this status."""

    def __init__(self, status: int, error: str, why: dict[str, Any] | None = None):
        super().__init__(error)
        self.status = status
        self.error = error
        self.why = why or {}


# ── password and session token ────────────────────────────────────────────────

def password_ok(password: str) -> bool:
    return hmac.compare_digest(_hash(password or ""), _DEMO_PASSWORD_HASH)


def password_hint() -> str | None:
    """Shown on the sign-in page only while the default demo password is in use."""
    return None if os.environ.get("SETU_DEMO_PASSWORD") else DEFAULT_DEMO_PASSWORD


def _sign(payload: str) -> str:
    return hmac.new(_SECRET, payload.encode(), hashlib.sha256).hexdigest()


def make_token(user_id: str, now: float | None = None) -> str:
    payload = base64.urlsafe_b64encode(f"{user_id}|{int(now or time.time())}".encode()).decode()
    return f"{payload}.{_sign(payload)}"


def read_token(token: str | None, now: float | None = None) -> str | None:
    """The user id in a valid, unexpired token; otherwise None."""
    if not token or "." not in token:
        return None
    payload, signature = token.rsplit(".", 1)
    if not hmac.compare_digest(signature, _sign(payload)):
        return None
    try:
        user_id, issued = base64.urlsafe_b64decode(payload.encode()).decode().rsplit("|", 1)
        issued_at = int(issued)
    except (ValueError, UnicodeDecodeError):
        return None
    if (now or time.time()) - issued_at > SESSION_TTL_S:
        return None
    return user_id


def set_session(response: Any, request: Request, user_id: str) -> None:
    secure = request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"
    response.set_cookie(COOKIE, make_token(user_id), max_age=SESSION_TTL_S, httponly=True, samesite="lax",
                        secure=secure, path="/")


def clear_session(response: Any) -> None:
    response.delete_cookie(COOKIE, path="/")


# ── who is asking ─────────────────────────────────────────────────────────────

def _kernel() -> Any:
    from apps.api.routes import kernel

    return kernel()


def session_user(request: Request) -> dict[str, Any] | None:
    """The signed-in demo user, or None. A token for a user no longer in users.yaml is ignored."""
    user_id = read_token(request.cookies.get(COOKIE))
    if user_id is None:
        return None
    return next((u for u in _kernel().users() if u["id"] == user_id), None)


def current_user(request: Request) -> dict[str, Any]:
    """FastAPI dependency for module routes: the signed-in user (id, name, roles, org_units, person_id).

        @router.get("/mine")
        def mine(user: dict = Depends(current_user)): ...
    """
    user = getattr(request.state, "user", None) or session_user(request)
    if user is None:
        raise AccessRefused(401, "Please sign in.")
    return user


def route_key(request: Request) -> str:
    route = request.scope.get("route")
    return f"{request.method} {getattr(route, 'path', request.url.path)}"


async def _claimed_user_ids(request: Request) -> list[str]:
    """Every `user_id` the caller put in the query string or the top level of a JSON body."""
    claimed = [v for v in request.query_params.getlist("user_id") if v]
    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        raw = await request.body()
        if raw:
            try:
                body = json.loads(raw)
            except ValueError:
                body = None
            if isinstance(body, dict) and body.get("user_id"):
                claimed.append(str(body["user_id"]))
    return claimed


async def guard(request: Request) -> None:
    """App-wide dependency: sign-in, session-wins and the route table in the rbac pack."""
    path = request.url.path
    if not path.startswith("/api/"):
        return                                   # the web console's files and the mocks
    key = route_key(request)
    if key in PUBLIC_ROUTES:
        return
    user = session_user(request)
    if user is None:
        raise AccessRefused(401, "Please sign in.")
    request.state.user = user
    for claimed in await _claimed_user_ids(request):
        if claimed != user["id"]:
            raise AccessRefused(403, f"You are signed in as {user['name']}; this request was made for someone else. "
                                     "Switch user to act as them.",
                                {"rule": "session-wins", "signed_in_as": user["id"], "claimed": claimed})
    access = route_access(user, key)
    if not access["allowed"]:
        _audit_refusal(user, key, access)
        raise AccessRefused(403, access["message"], access)


# ── role checks from the rbac pack ────────────────────────────────────────────

def _rbac() -> Any:
    k = _kernel()
    return k.registry.pack("rbac", k.clock.today())


def _check(user: dict[str, Any], given: dict[str, Any], output: str, table: str, key: str) -> dict[str, Any]:
    pack = _rbac()
    rule_ids: list[str] = []
    for role in user.get("roles") or []:
        decision = pack.evaluate({"role": role, **given})
        rule_ids = decision.rule_ids or rule_ids
        if decision.ok and decision.outputs.get(output):
            return {"allowed": True, "rule": decision.rule_ids[-1] if decision.rule_ids else None, "pack": pack.ref}
    needs = list(pack.tables.get(table, {}).get(key) or [])
    full = sorted(pack.tables.get("full_access_roles", {}).keys())
    return {"allowed": False, "rule": rule_ids[-1] if rule_ids else None, "pack": pack.ref, "needs_roles": sorted(set(needs + full) - {"*"}),
            "your_roles": list(user.get("roles") or [])}


def route_access(user: dict[str, Any], key: str) -> dict[str, Any]:
    result = _check(user, {"route": key}, "route_allowed", "route_roles", key)
    if not result["allowed"]:
        result["route"] = key
        result["message"] = (f"Your role can't do this. Rule {result['rule']} in {result['pack']} allows only: "
                             f"{', '.join(role_label(r) for r in result['needs_roles'])}.")
    return result


def page_access(user: dict[str, Any], page: str) -> dict[str, Any]:
    result = _check(user, {"page": page}, "page_allowed", "page_roles", page)
    if not result["allowed"]:
        result["page"] = page
        result["message"] = (f"This page is for {', '.join(role_label(r) for r in result['needs_roles'])}. "
                             f"Rule {result['rule']} in {result['pack']}.")
    return result


def home_page(user: dict[str, Any]) -> str:
    pack = _rbac()
    for role in user.get("roles") or []:
        if role in (pack.tables.get("home_page") or {}):
            decision = pack.evaluate({"role": role, "home": True})
            if decision.ok and decision.outputs.get("home_page"):
                return str(decision.outputs["home_page"])
    return str((pack.tables.get("home_page") or {}).get("default", "story"))


def me(user: dict[str, Any]) -> dict[str, Any]:
    """Everything the console needs to build a person's navigation."""
    pack = _rbac()
    pages = {page: page_access(user, page) for page in (pack.tables.get("page_roles") or {})}
    full = bool(set(user.get("roles") or []) & set((pack.tables.get("full_access_roles") or {}).keys()))
    # Staff accounts are linked from the people record, so the console is told who they are there.
    user = {**user, "person_id": org.person_for_user(_kernel(), user)}
    return {"user": user, "home": home_page(user), "pages": pages, "full_access": full, "rbac": pack.ref,
            "demo_switch": demo_switch_enabled()}


def demo_switch_enabled() -> bool:
    return os.environ.get("SETU_DEMO_SWITCH", "1") == "1"


def role_label(role: str) -> str:
    """A role as people write it: "it_lead" → "IT lead", "posh_committee" → "POSH committee"."""
    words = role.split("_")
    return " ".join(w.upper() if w in ("it", "hr", "posh", "dpo") else w for w in words)


def _audit_refusal(user: dict[str, Any], key: str, access: dict[str, Any]) -> None:
    from core.audit import AuditEntry

    _kernel().audit.append(AuditEntry(actor=f"human:{user['id']}", action="console.route", kind="policy", outcome="refused",
                                      inputs={"route": key}, policy_versions=[access["pack"]],
                                      rule_ids=[access["rule"]] if access.get("rule") else [],
                                      detail={"needs_roles": access.get("needs_roles", [])}))
