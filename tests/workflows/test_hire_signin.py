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
    mail = [m for m in kernel.mocks.records("mail", "message") if m["data"]["to"] == accounts[0]["email"] and "code is" in m["data"]["body"]][-1]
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


# ── real email for the code ───────────────────────────────────────────────────

def _signin_mail(k):
    return [m for m in k.mocks.records("mail", "message") if m["data"]["to"] == EMAIL][-1]


def _real_mail(monkeypatch, sent, fail=False):
    from mocks import signin_mail
    for name in signin_mail.NAMES:
        monkeypatch.setenv(name, "set-for-this-test")
    def deliver(for_address, subject, body):
        if fail:
            raise OSError("mail server is down")
        sent.append((for_address, body))
    monkeypatch.setattr(signin_mail, "deliver", deliver)
    def now(for_address, subject, body, done):          # the same work, without the background thread
        try:
            signin_mail.deliver(for_address, subject, body); done("delivered")
        except Exception:
            done("not_delivered")
    monkeypatch.setattr(signin_mail, "deliver_later", now)


def test_with_real_mail_on_the_code_is_in_the_email_and_nowhere_in_our_records(api, monkeypatch):
    client, server = api
    k, sent = server.K(), []
    _hire(k)
    _real_mail(monkeypatch, sent)
    client.post("/api/auth/first-signin/code", json={"email": EMAIL})
    assert len(sent) == 1 and sent[0][0] == EMAIL
    code = re.search(r"code is ([0-9A-F]{8})", sent[0][1]).group(1)
    assert code not in str(k.mocks.records()) and code not in str(k.store.query("SELECT * FROM audit"))
    assert client.get("/api/demo/inbox", params={"email": EMAIL}).json()["mails"] == []
    assert _signin_mail(k)["status"] == "delivered"
    r = client.post("/api/auth/first-signin/password", json={"email": EMAIL, "code": code, "password": PASSWORD})
    assert r.status_code == 200 and _sign_in(client).status_code == 200


def test_a_mail_failure_gives_the_same_answer_and_is_on_record(api, monkeypatch):
    client, server = api
    k = server.K()
    _hire(k)
    unknown = client.post("/api/auth/first-signin/code", json={"email": "nobody@tbo-synthetic.example"}).json()
    _real_mail(monkeypatch, [], fail=True)
    assert client.post("/api/auth/first-signin/code", json={"email": EMAIL}).json() == unknown
    assert _signin_mail(k)["status"] == "not_delivered"


def test_one_person_can_only_ask_for_a_few_codes_an_hour(api):
    client, server = api
    k = server.K()
    _hire(k)
    limit = k.registry.pack("joiners", k.clock.today()).tables["signin"]["codes_per_hour"]
    for n in range(limit + 3):
        k.clock.advance(60) if n else None
        client.post("/api/auth/first-signin/code", json={"email": EMAIL})
    assert len([m for m in k.mocks.records("mail", "message") if m["data"]["to"] == EMAIL]) == limit


# ── roles and withdrawn offers ────────────────────────────────────────────────

def _staff(client, user_id):
    assert client.post("/api/auth/login", json={"user_id": user_id, "password": "demo1234"}).status_code == 200


def test_only_the_hr_head_gives_a_role_and_it_counts_until_taken_back(api):
    client, server = api
    k = server.K()
    _hire(k)
    _set_password(client, k)
    give = {"person": HIRE, "role": "reporting_manager", "give": True, "reason": "leads the new team"}
    _staff(client, "USR-101")                                                # an HR partner, not the head
    assert client.post("/api/access/roles", json=give).status_code == 403
    _staff(client, "USR-103")
    refused = client.post("/api/access/roles", json={**give, "role": "finance_controller"})
    assert refused.status_code == 422, refused.text
    assert client.post("/api/access/roles", json={**give, "person": "USR-103"}).status_code == 403   # not to herself
    assert client.post("/api/access/roles", json={**give, "reason": ""}).status_code == 422
    assert client.post("/api/access/roles", json=give).status_code == 200
    assert client.post("/api/access/roles", json=give).status_code == 409                              # once
    assert k.principal(HIRE).roles == ["employee", "reporting_manager"]
    assert client.post("/api/access/roles", json={**give, "give": False}).status_code == 200
    assert k.principal(HIRE).roles == ["employee"]
    assert k.principal("USR-111").roles == next(u for u in k.users() if u["id"] == "USR-111")["roles"]


def test_a_withdrawn_offer_undoes_the_joining_and_ends_the_sign_in(kernel):
    from apps.api.routes import _joiner_service as joiners, _recruitment_service as svc
    from tests.conftest import settle
    from tests.workflows.test_recruitment import open_job, to_offer_extended

    a = to_offer_extended(kernel, open_job(kernel))
    svc.candidate_act(kernel, a["application_id"], a["access_code"], "offer_response", {"response": "accept"})
    settle(kernel)
    person = "EMP-R" + a["application_id"].split("-")[1]
    head = next(u for u in kernel.users() if "hr_head" in u["roles"])
    ops = next(u for u in kernel.users() if "hr_ops" in u["roles"])
    with pytest.raises(joiners.JoinerError):
        joiners.withdraw(kernel, ops, person, "they never signed the papers")
    with pytest.raises(joiners.JoinerError):
        joiners.withdraw(kernel, head, person, "")
    out = joiners.withdraw(kernel, head, person, "the post was closed")
    assert out["failed"] == [] and out["undone"] >= 4
    directory = kernel.registry.connectors["directory"]
    assert [x["status"] for x in directory.query("accounts", {}) if x["employee_ref"] == person] == ["suspended"]
    run = kernel.store.one("SELECT id, status FROM workflow_runs WHERE workflow='onboarding' AND subject=?", (person,))
    assert run["status"] == "compensated"
    assert not kernel.store.query("SELECT 1 FROM human_queue WHERE run_id=? AND status='open'", (run["id"],))
    assert person not in [j["person_id"] for j in joiners.page(kernel, head)["joiners"]]
    with pytest.raises(joiners.JoinerError):                                 # pressing twice undoes once
        joiners.withdraw(kernel, head, person, "the post was closed")
    assert any(e["event"] == "hire.offer_withdrawn" for e in kernel.sor.events(person))


def test_the_history_log_names_a_hire(api):
    client, server = api
    k = server.K()
    _hire(k, start="2027-01-04")
    _set_password(client, k)
    _staff(client, "USR-103")
    entry = next(e for e in client.get("/api/audit").json() if e["actor"] == f"human:{HIRE}")
    assert entry["who"] == "Asha Verma"


def test_the_email_gives_the_expiry_in_indian_time():
    from mocks.tbo import _plain_time

    assert _plain_time("2026-12-23T08:55:35+00:00") == "2:25 pm on 23 December, Indian time"
    assert _plain_time("2026-12-23T19:05:00+00:00") == "12:35 am on 24 December, Indian time"


def test_the_offer_page_gives_the_new_work_email_to_the_hire_only_after_they_accept(kernel):
    from tests.conftest import settle
    from tests.workflows.test_recruitment import open_job, to_offer_extended
    from apps.api.routes import _recruitment_service as svc

    a = to_offer_extended(kernel, open_job(kernel))
    assert svc.status_view(kernel, a["application_id"], a["access_code"])["work_email"] is None
    svc.candidate_act(kernel, a["application_id"], a["access_code"], "offer_response", {"response": "accept"})
    settle(kernel)
    assert svc.status_view(kernel, a["application_id"], a["access_code"])["work_email"].endswith("@tbo-synthetic.example")


def test_the_pretend_inbox_shows_the_newest_code_and_a_forgotten_password_can_be_replaced(api):
    client, server = api
    k = server.K()
    _hire(k)
    inbox = lambda: re.search(r"code is ([0-9A-F]{8})", client.get("/api/demo/inbox", params={"email": EMAIL}).json()["mails"][-1]["body"]).group(1)  # noqa: E731
    for password in ("the-first-password", "the-second-password"):
        client.post("/api/auth/first-signin/code", json={"email": EMAIL})
        assert client.post("/api/auth/first-signin/password", json={"email": EMAIL, "code": inbox(), "password": password}).status_code == 200
        assert _sign_in(client, password).status_code == 200
        client.post("/api/auth/logout")
        k.clock.advance(120)
    assert _sign_in(client, "the-first-password").status_code == 401


def test_a_withdrawn_hire_never_signs_in_even_if_the_directory_was_down_and_the_undo_is_finished_later(api):
    from apps.api.routes import _joiner_service as joiners, _recruitment_service as svc
    from tests.conftest import settle
    from tests.workflows.test_recruitment import open_job, to_offer_extended

    client, server = api
    k = server.K()
    a = to_offer_extended(k, open_job(k))
    svc.candidate_act(k, a["application_id"], a["access_code"], "offer_response", {"response": "accept"})
    settle(k)
    person = "EMP-R" + a["application_id"].split("-")[1]
    directory = k.registry.connectors["directory"]
    account = lambda: next(x for x in directory.query("accounts", {}) if x["employee_ref"] == person)  # noqa: E731
    email = account()["email"]
    client.post("/api/auth/first-signin/code", json={"email": email})
    code = re.search(r"code is ([0-9A-F]{8})", client.get("/api/demo/inbox", params={"email": email}).json()["mails"][-1]["body"]).group(1)
    assert client.post("/api/auth/first-signin/password", json={"email": email, "code": code, "password": PASSWORD}).status_code == 200

    head = next(u for u in k.users() if "hr_head" in u["roles"])
    k.mocks.set_chaos("directory", "down")
    out = joiners.withdraw(k, head, person, "the post was closed")
    assert out["failed"], "the failed undo must be reported"
    k.mocks.clear_chaos("directory")
    assert account()["status"] == "active", "the outage left the account on: this is the dangerous case"

    k.clock.advance(60 * 24 * 3600)      # sixty days: past the joining day
    assert client.post("/api/auth/login", json={"email": email, "password": PASSWORD}).status_code in (401, 403)
    assert person not in [h["id"] for h in k.hire_accounts()]

    unfinished = joiners.page(k, head)["unfinished"]
    assert [u["person_id"] for u in unfinished] == [person] and unfinished[0]["left"]
    done = joiners.finish_undo(k, head, person)
    assert done["failed"] == [] and account()["status"] == "suspended"
    assert joiners.page(k, head)["unfinished"] == []
