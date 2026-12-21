"""A hired person signs in with their own work email and password, from their joining day, and loses access
the moment their account is suspended. Everything here uses synthetic people and the TBO directory mock."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from tests.conftest import start_clock_at

HIRE = "EMP-R90001"
EMAIL = "asha.verma@tbo-synthetic.example"
PASSWORD = "a-long-synthetic-pass"


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setenv("SETU_VAR", str(tmp_path))
    monkeypatch.setenv("SETU_WORKER", "0")
    from apps.api import server
    server.holder.kernel = None
    with TestClient(server.app) as client:
        yield client, server
    if server.holder.kernel:
        server.holder.kernel.store.close()
    server.holder.kernel = None


def _hire(k, start: str = "2026-12-21") -> None:
    """What onboarding leaves behind for a hire: a person, their first employment spell, a directory account."""
    k.sor.create_person(HIRE, "employee", "Asha Verma", {"start_date": start}, actor="test")
    k.sor.add_spell(f"SP-{HIRE}-1", HIRE, start, "full_time", "L2")
    directory = k.registry.connectors["directory"]
    directory.execute("create_account", {"display_name": "Asha Verma", "email_local": "asha.verma", "org_unit": "ENG",
                                         "employee_ref": HIRE}, f"onb:{HIRE}:account:v4")


def _code(k) -> str:
    mails = [m for m in k.mocks.records("mail", "message") if m["data"]["to"] == EMAIL]
    return re.search(r"code is ([0-9A-F]{8})", mails[-1]["data"]["body"]).group(1)


def _set_password(client, k) -> None:
    client.post("/api/auth/first-signin/code", json={"email": EMAIL})
    r = client.post("/api/auth/first-signin/password", json={"email": EMAIL, "code": _code(k), "password": PASSWORD})
    assert r.status_code == 200, r.text


def _sign_in(client, password: str = PASSWORD):
    return client.post("/api/auth/login", json={"email": EMAIL, "password": password})


def test_a_hire_sets_a_password_with_an_emailed_code_and_signs_in_as_an_employee(api):
    client, server = api
    k = server.K()
    _hire(k)
    _set_password(client, k)
    r = _sign_in(client)
    assert r.status_code == 200
    me = client.get("/api/auth/me").json()
    assert me["user"]["id"] == HIRE and me["user"]["roles"] == ["employee"]
    assert k.principal(HIRE).roles == ["employee"]


def test_the_code_is_never_returned_and_works_only_once(api):
    client, server = api
    k = server.K()
    _hire(k)
    sent = client.post("/api/auth/first-signin/code", json={"email": EMAIL}).json()
    assert "code" not in sent and not re.search(r"[0-9A-F]{8}", str(sent))
    code = _code(k)
    first = client.post("/api/auth/first-signin/password", json={"email": EMAIL, "code": code, "password": PASSWORD})
    again = client.post("/api/auth/first-signin/password", json={"email": EMAIL, "code": code, "password": "another-long-pass"})
    assert first.status_code == 200 and again.status_code == 400
    assert _sign_in(client).status_code == 200


def test_an_unknown_email_gets_the_same_answer_and_no_mail(api):
    client, server = api
    k = server.K()
    before = len(k.mocks.records("mail", "message"))
    r = client.post("/api/auth/first-signin/code", json={"email": "nobody@tbo-synthetic.example"})
    assert r.status_code == 200 and len(k.mocks.records("mail", "message")) == before


def test_no_sign_in_before_the_joining_day(api):
    client, server = api
    k = server.K()
    _hire(k, start="2027-01-04")
    _set_password(client, k)
    early = _sign_in(client)
    assert early.status_code == 403 and "2027-01-04" in early.json()["error"]
    assert _sign_in(client, "wrong-password-here").status_code == 401        # a wrong password learns nothing
    assert HIRE not in [u["id"] for u in k.users()]


def test_a_suspension_ends_access_and_the_open_session_with_it(api):
    client, server = api
    k = server.K()
    _hire(k)
    _set_password(client, k)
    assert _sign_in(client).status_code == 200
    k.registry.connectors["directory"].execute("suspend_account", {"employee_ref": HIRE}, f"exit:{HIRE}:suspend")
    assert client.get("/api/auth/me").json()["user"] is None          # the cookie still exists; it no longer counts
    assert _sign_in(client).status_code == 401


def test_retrying_account_creation_makes_one_account(api):
    _, server = api
    k = server.K()
    _hire(k)
    k.registry.connectors["directory"].execute("create_account", {"display_name": "Asha Verma", "email_local": "asha.verma",
                                                                    "org_unit": "ENG", "employee_ref": HIRE}, f"onb:{HIRE}:account:v4")
    accounts = [a for a in k.registry.connectors["directory"].query("accounts", {}) if a["employee_ref"] == HIRE]
    assert len(accounts) == 1


def test_wrong_passwords_lock_the_account_for_an_hour(api):
    client, server = api
    k = server.K()
    _hire(k)
    _set_password(client, k)
    tries = k.registry.pack("joiners", k.clock.today()).tables["signin"]["wrong_tries_before_lock"]
    for _ in range(tries):
        assert _sign_in(client, "wrong-password-here").status_code == 401
    assert _sign_in(client).status_code == 429


def test_a_hire_is_never_offered_by_the_demo_shortcuts(api):
    client, server = api
    k = server.K()
    _hire(k)
    _set_password(client, k)
    assert HIRE not in [a["id"] for a in client.get("/api/auth/accounts").json()["accounts"]]
    client.post("/api/auth/login", json={"user_id": "USR-3310", "password": "demo1234"})
    assert client.post("/api/auth/switch", json={"to": HIRE}).status_code == 404
    assert client.post("/api/auth/login", json={"user_id": HIRE, "password": "demo1234"}).status_code == 401


def test_a_hire_can_use_the_teams_view_from_day_one(api):
    client, server = api
    k = server.K()
    _hire(k)
    _set_password(client, k)
    _sign_in(client)
    out = client.post("/api/teams/preview", json={"text": "hi"}).json()
    assert "isn't linked" not in out["reply"]["text"]


def test_staff_never_see_a_hires_code_and_the_pretend_inbox_is_demo_only(api, monkeypatch):
    client, server = api
    k = server.K()
    _hire(k)
    client.post("/api/auth/first-signin/code", json={"email": EMAIL})
    code = _code(k)
    client.post("/api/auth/login", json={"user_id": "USR-113", "password": "demo1234"})       # HR ops
    assert code not in str(client.get("/api/mocks/records", params={"system": "mail"}).json())
    assert code in str(client.get("/api/demo/inbox", params={"email": EMAIL}).json())
    monkeypatch.setenv("SETU_DEMO_SWITCH", "0")
    assert client.get("/api/demo/inbox", params={"email": EMAIL}).status_code == 404


def test_a_candidate_hired_through_the_rounds_gets_an_account_that_opens_on_their_joining_day(kernel):
    """The whole path, not a planted account: requisition → rounds → accepted offer → onboarding → sign-in."""
    from apps.api.routes import _recruitment_service as svc
    from tests.conftest import settle
    from tests.workflows.test_recruitment import open_job, to_offer_extended

    a = to_offer_extended(kernel, open_job(kernel))
    svc.candidate_act(kernel, a["application_id"], a["access_code"], "offer_response", {"response": "accept"})
    settle(kernel)
    employee = "EMP-R" + a["application_id"].split("-")[1]
    accounts = [x for x in kernel.registry.connectors["directory"].query("accounts", {}) if x["employee_ref"] == employee]
    assert len(accounts) == 1 and accounts[0]["status"] == "active"
    start = kernel.sor.spells(employee)[0]["start_date"]
    kernel.registry.connectors["directory"].execute("issue_activation", {"employee_ref": employee, "expires_at": "2999-01-01T00:00:00+00:00"}, f"t:{employee}")
    mail = [m for m in kernel.mocks.records("mail", "message") if m["data"]["to"] == accounts[0]["email"]][-1]
    code = re.search(r"code is ([0-9A-F]{8})", mail["data"]["body"]).group(1)
    assert kernel.registry.connectors["directory"].execute("activate", {"employee_ref": employee, "code": code, "password": PASSWORD,
                                                                        "now": "2026-12-21T05:00:00+00:00"}, f"a:{employee}")["ok"]
    assert (employee in [u["id"] for u in kernel.users()]) == (kernel.clock.today() >= start)


def test_a_directory_outage_stops_hire_sign_in_and_nothing_else(kernel, monkeypatch):
    directory = kernel.registry.connectors["directory"]
    def down(*a, **k):
        raise RuntimeError("directory returned 500")
    monkeypatch.setattr(directory, "query", down)
    assert kernel.hire_accounts() == [] and kernel.principal("USR-3310").id == "USR-3310"
