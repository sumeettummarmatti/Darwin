"""Org API: profile masking per role, reveal-with-purpose is audited, the importer is HR-only."""

from pathlib import Path

from apps.api.routes import kernel

TEMPLATE = (Path(__file__).resolve().parents[2] / "data" / "import_template.csv").read_text()


def _personal(profile: dict) -> dict:
    return {f["field"]: f for f in profile["personal"]}


def test_manager_sees_team_job_and_leave_but_no_personal_identifiers(client, login_as):
    login_as("USR-111")                                   # Rohan Das, Rahul's manager
    p = client.get("/api/org/people/EMP-3310").json()
    assert p["relation"] == "manager" and p["manager"]["name"] == "Rohan Das"
    assert p["personal"] == [] and p["personal_hidden"] >= 5   # no PAN, bank, phone…
    assert p["leave"]["visibility"] == "full" and p["pay"]["visibility"] == "hidden"
    assert "SYNPA" not in str(p)


def test_hr_sees_personal_fields_masked_never_raw(client, login_as):
    login_as("USR-101")
    p = client.get("/api/org/people/EMP-3310").json()
    fields = _personal(p)
    assert fields["bank_account"]["visibility"] == "masked" and fields["bank_account"]["revealable"]
    assert fields["pan"]["visibility"] == "masked"
    assert "SYNPA" not in str(p) and "SYN-0000" not in str(p)
    assert p["pay"]["visibility"] == "full" and p["history"]["visibility"] == "full"


def test_colleague_sees_only_job_information(client, login_as):
    login_as("USR-2207")                                  # Tanvi, not in Rahul's line
    p = client.get("/api/org/people/EMP-3310").json()
    assert p["relation"] == "other" and p["personal"] == []
    assert p["leave"]["visibility"] == "hidden" and p["history"]["visibility"] == "hidden"
    assert p["job"]["department"] == "Engineering" and p["job"]["state"] == "Karnataka"


def test_reveal_needs_purpose_and_is_audited(client, login_as):
    login_as("USR-101")
    k = kernel()
    before = len(k.store.query("SELECT seq FROM audit WHERE action='org.reveal_field'"))

    no_reason = client.post("/api/org/people/EMP-3310/reveal", json={"field": "bank_account", "purpose": "payroll", "reason": ""})
    assert no_reason.status_code == 400

    wrong = client.post("/api/org/people/EMP-3310/reveal",
                        json={"field": "bank_account", "purpose": "statutory", "reason": "Checking the March transfer"})
    assert wrong.status_code == 403 and "payroll" in wrong.json()["why"]["allowed_purposes"]

    ok = client.post("/api/org/people/EMP-3310/reveal",
                     json={"field": "bank_account", "purpose": "payroll", "reason": "Checking the March transfer"})
    assert ok.status_code == 200 and ok.json()["value"].startswith("SYN-")
    rows = k.store.query("SELECT * FROM audit WHERE action='org.reveal_field' ORDER BY seq")
    assert len(rows) == before + 2
    assert [r["outcome"] for r in rows[-2:]] == ["refused", "ok"] and rows[-1]["actor"] == "human:USR-101"
    assert any(e["event"] == "pii.revealed" for e in k.sor.events("EMP-3310"))   # the person can see it was viewed


def test_manager_cannot_reveal_and_the_refusal_is_audited(client, login_as):
    login_as("USR-111")
    r = client.post("/api/org/people/EMP-3310/reveal", json={"field": "pan", "purpose": "payroll", "reason": "Just curious about it"})
    assert r.status_code == 403
    last = kernel().store.query("SELECT outcome, actor FROM audit WHERE action='org.reveal_field' ORDER BY seq DESC LIMIT 1")[0]
    assert last == {"outcome": "refused", "actor": "human:USR-111"}


def test_directory_structure_and_chart(client, login_as):
    login_as("USR-3310")
    s = client.get("/api/org/structure").json()
    assert len(s["entities"]) == 3 and len(s["departments"]) == 8 and s["me"] == "EMP-3310"
    d = client.get("/api/org/people", params={"department": "DEP-SALES", "branch": "BR-DXB"}).json()
    assert d["count"] > 0 and all(p["city"] == "Dubai" for p in d["people"])
    chart = client.get("/api/org/chart").json()
    assert len(chart["nodes"]) == d["total"]
    assert sum(1 for n in chart["nodes"] if not n["manager_id"]) == 1             # one top of the tree


def test_import_is_hr_only_and_idempotent_over_http(client, login_as):
    login_as("USR-111")
    assert client.post("/api/org/import/check", json={"csv": TEMPLATE}).status_code == 403
    login_as("USR-113")                                   # HR operations
    check = client.post("/api/org/import/check", json={"csv": TEMPLATE}).json()
    assert check["summary_text"].startswith("10 to create")
    body = {"csv": TEMPLATE, "mapping": check["mapping"], "idempotency_key": "http-1"}
    first = client.post("/api/org/import/apply", json=body).json()
    second = client.post("/api/org/import/apply", json=body).json()
    assert first["created"] == 10 and second.get("replayed") and second["created"] == 10
    again = client.post("/api/org/import/apply", json={**body, "idempotency_key": "http-2"}).json()
    assert again["summary_text"] == "0 created, 0 updated, 10 unchanged"


def test_a_past_job_is_only_for_those_who_may_see_history(client, login_as):
    today = kernel().clock.today()
    login_as("USR-2207")
    assert client.get(f"/api/org/people/EMP-3310/on/{today}").status_code == 403
    login_as("USR-101")
    then, now = client.get(f"/api/org/people/EMP-3310/on/{today}").json(), client.get("/api/org/people/EMP-3310").json()
    assert then["job"]["title"] == now["job"]["title"] and then["job"]["manager"] == now["manager"]["name"]
    assert client.get("/api/org/people/EMP-3310/on/2099-01-01").status_code == 422
