"""Sign-in, session-wins and role checks on the HTTP API."""

import re

from fastapi.routing import APIRoute

from apps.api import auth

# Routes that answer without a session. Everything else under /api must say 401.
ALLOW_ANONYMOUS = {
    "GET /api/health",
    "GET /api/auth/accounts",
    "GET /api/auth/me",
    "POST /api/auth/login",
    "POST /api/auth/logout",
    "POST /api/auth/first-signin/code", "POST /api/auth/first-signin/password",   # a hire before their first sign-in
    "GET /api/demo/inbox",                     # demo mode only; 404 otherwise (tests/workflows/test_hire_signin.py)
    "POST /api/teams/messages", "GET /api/outside/read/{what}",    # checks SETU_TEAMS_SECRET instead of a session
}


def _api_routes():
    from apps.api import server

    def flatten(routes):
        for route in routes:
            # Newer FastAPI keeps an included router (the module routes) as one wrapper entry.
            inner = getattr(route, "original_router", None)
            yield from flatten(inner.routes) if inner is not None else [route]

    for route in flatten(server.app.routes):
        if isinstance(route, APIRoute) and route.path.startswith("/api/"):
            for method in sorted(route.methods - {"HEAD", "OPTIONS"}):
                yield method, route.path


def test_every_api_route_needs_a_session_except_the_allow_list(anon_client):
    seen = set()
    for method, path in _api_routes():
        key = f"{method} {path}"
        seen.add(key)
        url = re.sub(r"\{[^}]+\}", "x", path)
        r = anon_client.request(method, url, json={} if method != "GET" else None)
        asked_to_sign_in = r.status_code == 401 and r.json().get("error") == "Please sign in."
        if key in ALLOW_ANONYMOUS:
            assert not asked_to_sign_in, key      # login itself may still say 401 for a wrong password
        else:
            assert asked_to_sign_in, f"{key} answered {r.status_code} without a session"
    assert ALLOW_ANONYMOUS <= seen, "the allow-list names a route that no longer exists"
    assert auth.PUBLIC_ROUTES == ALLOW_ANONYMOUS, "keep this test's allow-list and auth.PUBLIC_ROUTES the same"


def test_login_wrong_password_and_logout(anon_client):
    assert anon_client.get("/api/auth/me").json() == {"user": None}
    bad = anon_client.post("/api/auth/login", json={"user_id": "USR-101", "password": "nope"})
    assert bad.status_code == 401
    ok = anon_client.post("/api/auth/login", json={"user_id": "USR-101", "password": "demo1234"})
    assert ok.status_code == 200 and ok.json()["user"]["id"] == "USR-101"
    assert anon_client.get("/api/bootstrap").status_code == 200
    anon_client.post("/api/auth/logout")
    assert anon_client.get("/api/bootstrap").status_code == 401


def test_forged_or_expired_cookie_is_rejected(anon_client):
    token = auth.make_token("USR-103")
    payload, _ = token.rsplit(".", 1)
    anon_client.cookies.set(auth.COOKIE, payload + "." + "0" * 64)
    assert anon_client.get("/api/bootstrap").status_code == 401
    anon_client.cookies.set(auth.COOKIE, auth.make_token("USR-103", now=1))
    assert anon_client.get("/api/bootstrap").status_code == 401


def test_session_user_wins_over_a_claimed_user_id(client, login_as):
    login_as("USR-3310")
    r = client.post("/api/intent", json={"user_id": "USR-103", "text": "How many casual leaves do I have?"})
    assert r.status_code == 403 and r.json()["why"]["rule"] == "session-wins"
    assert client.get("/api/queue", params={"user_id": "USR-101"}).status_code == 403
    # Without a user_id the session user acts.
    r = client.post("/api/intent", json={"text": "How many casual leaves do I have?"})
    assert r.status_code == 200 and "casual" in r.json()["reply"]


def test_role_refusal_names_the_rule_and_pack(client, login_as):
    me = login_as("USR-3310")
    assert me["home"] == "chat"
    assert me["pages"]["audit"]["allowed"] is False and me["pages"]["chat"]["allowed"] is True
    r = client.post("/api/reserved", json={"yaml": "x"})
    assert r.status_code == 403
    why = r.json()["why"]
    assert why["rule"] == "RBAC-003" and why["pack"].startswith("rbac@v")
    assert "RBAC-003" in r.json()["error"]
    # HR sees everything and lands on the dashboard.
    me = login_as("USR-103")
    assert me["home"] == "overview" and all(p["allowed"] for p in me["pages"].values())


def test_role_homes(login_as):
    assert login_as("USR-111")["home"] == "inbox"
    assert login_as("USR-104")["home"] == "inbox"
    assert login_as("USR-106")["home"] == "privacy"
    assert login_as("USR-109")["home"] == "inbox"


def test_demo_switch_relogs_in_as_another_user(client, monkeypatch):
    r = client.post("/api/auth/switch", json={"to": "USR-4821"})
    assert r.status_code == 200 and r.json()["user"]["id"] == "USR-4821"
    assert client.get("/api/auth/me").json()["user"]["id"] == "USR-4821"
    monkeypatch.setenv("SETU_DEMO_SWITCH", "0")
    assert client.post("/api/auth/switch", json={"to": "USR-103"}).status_code == 403
