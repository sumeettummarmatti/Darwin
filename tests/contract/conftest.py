"""In-process API client for contract tests, with a sign-in helper."""

import pytest
from fastapi.testclient import TestClient

DEMO_PASSWORD = "demo1234"


@pytest.fixture
def anon_client(tmp_path, monkeypatch):
    """A client with no session. Most tests want `client`, which is signed in."""
    monkeypatch.setenv("SETU_VAR", str(tmp_path))
    monkeypatch.setenv("SETU_WORKER", "0")
    from apps.api import server
    server.holder.kernel = None
    with TestClient(server.app) as c:
        yield c
    if server.holder.kernel:
        server.holder.kernel.store.close()
    server.holder.kernel = None


def login(client: TestClient, user_id: str) -> dict:
    """Sign in as a demo user; the session cookie stays on the client for later calls."""
    r = client.post("/api/auth/login", json={"user_id": user_id, "password": DEMO_PASSWORD})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture
def client(anon_client):
    """Signed in as the HR Head (sees everything). Call `login(client, ...)` to act as someone else."""
    login(anon_client, "USR-103")
    return anon_client


@pytest.fixture
def login_as(anon_client):
    """`login_as("USR-101")` signs the shared test client in as that demo user."""
    return lambda user_id: login(anon_client, user_id)
