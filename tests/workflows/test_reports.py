"""Reports: computed from the data, small groups suppressed, names only for HR, AI proposes a checked spec only."""

from __future__ import annotations

import csv
import io
import json

import pytest
from fastapi.testclient import TestClient

from apps.api.routes import _reports_service as svc
from skills.report_query.spec_check import check_spec


def _user(kernel, user_id):
    return next(u for u in kernel.users() if u["id"] == user_id)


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


def _login(client, user_id):
    assert client.post("/api/auth/login", json={"user_id": user_id, "password": "demo1234"}).status_code == 200


# ── happy path: numbers come from the database and add up ─────────────────────

def test_headcount_matches_the_record_and_drills_to_the_same_people(kernel):
    hr = _user(kernel, "USR-103")
    report = svc.run(kernel, hr, {"report": "headcount", "group_by": "department"})
    active = [p for p in kernel.sor.people("employee", limit=10000) if p["attrs"].get("status") == "active"]
    assert report["total"]["people"] == len(active)
    eng = next(r for r in report["rows"] if r["group"] == "ENG")
    rows = svc.drill(kernel, hr, {"report": "headcount", "group_by": "department"}, "ENG")["rows"]
    assert len(rows) == eng["people"] and all(r["department"] == "Engineering" for r in rows)

    # A new active employee changes the number: nothing is hardcoded.
    kernel.sor.create_person("EMP-9901", "employee", "Test Person", {"status": "active", "org_unit": "ENG", "grade": "L3",
                                                                     "location": "IN-KA", "date_of_joining": "2026-01-05"})
    again = svc.run(kernel, hr, {"report": "headcount", "group_by": "department"})
    assert next(r for r in again["rows"] if r["group"] == "ENG")["people"] == eng["people"] + 1


def test_every_standard_report_runs(kernel):
    hr = _user(kernel, "USR-103")
    for name in kernel.registry.pack("reports", kernel.clock.today()).tables["reports"]:
        out = svc.run(kernel, hr, {"report": name})
        assert out["columns"] and "rows" in out, name
    movements = svc.run(kernel, hr, {"report": "movements"})
    assert movements["total"]["leavers"] >= 12           # the seeded leavers are counted by month


def test_department_head_sees_only_own_departments_and_no_names(kernel):
    head = _user(kernel, "USR-114")                         # Head of Engineering: ENG and DATA
    report = svc.run(kernel, head, {"report": "headcount"})
    assert {r["group"] for r in report["rows"]} <= {"ENG", "DATA"}
    drill = svc.drill(kernel, head, {"report": "headcount"}, "ENG")
    assert drill["names_hidden"] and drill["rows"] and all("name" not in r for r in drill["rows"])
    assert "name" not in [c[0] for c in drill["columns"]]
    hr_drill = svc.drill(kernel, _user(kernel, "USR-103"), {"report": "headcount"}, "ENG")
    assert all(r["name"] for r in hr_drill["rows"])


def test_an_employee_cannot_open_reports(kernel):
    with pytest.raises(svc.ReportError) as exc:
        svc.run(kernel, _user(kernel, "USR-3310"), {"report": "headcount"})
    assert exc.value.status == 403 and "RP-004" in str(exc.value)


# ── small groups ─────────────────────────────────────────────────────────────

def test_small_groups_are_suppressed_and_cannot_be_opened(kernel):
    hr = _user(kernel, "USR-103")
    report = svc.run(kernel, hr, {"report": "attrition", "group_by": "grade"})
    small = [r for r in report["rows"] if r["suppressed"]]
    assert small, "the L7 group is smaller than k_min"
    for r in small:
        assert r["attrition_pct"] == r["leavers"] == r["at_start"] == svc.TOO_FEW
    with pytest.raises(svc.ReportError) as exc:
        svc.drill(kernel, hr, {"report": "attrition", "group_by": "grade"}, small[0]["group"])
    assert exc.value.status == 403 and "RP-003" in str(exc.value)
    big = next(r for r in report["rows"] if not r["suppressed"])
    assert isinstance(big["leavers"], int)
    assert len(svc.drill(kernel, hr, {"report": "attrition", "group_by": "grade"}, big["group"])["rows"]) == big["leavers"]


# ── the spec checker and "ask a question" ────────────────────────────────────

ALLOWED = {"reports": {"headcount": {"dimensions": ["department"], "filters": ["department"]}},
           "values": {"department": ["ENG"], "location": [], "grade": []}}


@pytest.mark.parametrize("bad", [
    "SELECT * FROM people",
    {"report": "salaries"},
    {"report": "headcount", "sql": "DROP TABLE people"},
    {"report": "headcount", "group_by": "religion"},
    {"report": "headcount", "filters": {"department": ["ENG' OR 1=1 --"]}},
    {"report": "headcount", "filters": {"date_of_birth": ["1990-01-01"]}},
])
def test_a_spec_outside_the_allow_list_is_refused(bad):
    spec, problems = check_spec(bad, ALLOWED)
    assert spec is None and problems


def test_ask_returns_a_checked_spec_and_runs_nothing(kernel):
    hr = _user(kernel, "USR-103")
    runs_before = kernel.store.one("SELECT COUNT(*) AS n FROM workflow_runs")["n"]
    out = svc.ask(kernel, hr, "What was attrition by grade last year?")
    assert out["accepted"] and out["spec"]["report"] == "attrition" and out["spec"]["group_by"] == "grade"
    assert out["spec"]["filters"]["date_from"].endswith("-01-01")
    assert kernel.store.one("SELECT COUNT(*) AS n FROM workflow_runs")["n"] == runs_before + 1   # only the question run
    call = kernel.store.one("SELECT * FROM model_calls WHERE run_id=?", (out["run_id"],))
    sent = json.loads(call["outbound_payload"])
    assert set(sent) <= {"args.question", "args.allowed"}                 # no people, no numbers
    assert "Rahul" not in call["outbound_payload"]


def test_model_output_that_is_not_an_allowed_spec_is_refused(kernel, monkeypatch):
    spec = kernel.registry.skills["report.query"]
    monkeypatch.setattr(spec, "simulate", lambda payload, tier: {
        "spec": {"report": "headcount", "sql": "SELECT name, salary FROM people"}, "explanation": "x", "confidence": 0.99})
    out = svc.ask(kernel, _user(kernel, "USR-103"), "show me everyone's salary")
    assert out["accepted"] is False and out["spec"] is None
    assert any("unexpected field" in p for p in out["problems"])
    assert not [i for i in kernel.queue.list("open") if i["run_id"] == out["run_id"]]   # refused on screen, not dumped on HR
    with pytest.raises(svc.ReportError) as exc:                      # and the run endpoint refuses it too
        svc.run(kernel, _user(kernel, "USR-103"), out["proposed"])
    assert exc.value.status == 422


# ── API: CSV matches the screen, saved reports, retries ──────────────────────

def test_csv_matches_the_on_screen_numbers_and_saved_reports_are_per_user(api):
    client, server = api
    assert client.post("/api/reports/run", json={"spec": {"report": "headcount"}}).status_code == 401
    _login(client, "USR-103")
    spec = {"report": "attrition", "group_by": "department"}
    screen = client.post("/api/reports/run", json={"spec": spec}).json()
    text = client.get("/api/reports/export.csv", params={"spec": json.dumps(spec)}).text
    table = list(csv.reader(io.StringIO(text)))
    assert table[0] == [title for _, title in screen["columns"]]
    for row, line in zip(screen["rows"] + [screen["total"]], table[1:]):
        assert line == ["" if row.get(key) is None else str(row.get(key)) for key, _ in screen["columns"]]
    assert len(table) == len(screen["rows"]) + 2

    group = screen["rows"][0]["group"]
    drill = client.post("/api/reports/drill", json={"spec": spec, "group": group}).json()
    drill_csv = list(csv.reader(io.StringIO(client.get("/api/reports/drill.csv", params={"spec": json.dumps(spec), "group": group}).text)))
    assert len(drill_csv) == len(drill["rows"]) + 1

    for _ in range(5):                                   # saving the same name again updates, never duplicates
        assert client.post("/api/reports/saved", json={"name": "Attrition by team", "spec": spec}).status_code == 200
    assert [s["name"] for s in client.get("/api/reports/saved").json()] == ["Attrition by team"]
    _login(client, "USR-114")
    assert client.get("/api/reports/saved").json() == []
    refused = client.post("/api/reports/saved", json={"name": "bad", "spec": {"report": "headcount", "sql": "x"}})
    assert refused.status_code == 422


def test_saving_and_removing_a_report_is_in_the_history(kernel):
    user = next(u for u in kernel.users() if u["id"] == "USR-103")
    saved = svc.save(kernel, user, "Mine", {"report": "movements"})
    svc.delete_saved(kernel, user, saved["id"])
    assert [r["action"] for r in kernel.store.query("SELECT action FROM audit WHERE action LIKE 'report.%' ORDER BY seq")][-2:] == ["report.saved", "report.removed"]


def test_headcount_as_it_was_on_a_past_day(kernel):
    user = next(u for u in kernel.users() if u["id"] == "USR-103")
    count = lambda day: svc.run(kernel, user, {"report": "headcount", "group_by": "department", "filters": {"date_to": day} if day else {}})["total"]["people"]
    everyone = [svc._person_row(p) for p in svc.org.employees(kernel)]
    day = "2025-06-30"
    assert count(day) == sum(bool(p["joined"]) and p["joined"] <= day and (p["status"] == "active" or bool(p["left"] and p["left"] >= day)) for p in everyone)
    assert count(kernel.clock.today()) == count(None) and count("1990-01-01") == 0
