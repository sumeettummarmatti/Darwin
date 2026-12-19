"""Recruitment: requisition to offer. The AI reads, drafts and summarises; rules score; people decide."""

from __future__ import annotations

import copy
import re
import threading
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from apps.api.routes import _recruitment_service as svc
from core.queue import QueueError
from core.rules.packs import PackLoadError, parse_pack
from core.types import Principal
from skills.recruit_extract_claims.handler import check_claims
from skills.recruit_screen_questions.handler import blocked_terms, check_questions
from tests.conftest import decide_open, settle

PANELS = {"backend_engineer": {"tech": ["USR-111"], "design": ["USR-114"], "hm": ["USR-102"]},
          "data_analyst": {"case": ["USR-111"], "hm": ["USR-102"]}}
STRONG = ("Diya Raman. Senior engineer in Pune. 7 years building backend services for an online travel company. "
          "Ran the fares API at 40 million requests a day with p99 latency under 90 ms. Languages: Java, Go, Python. "
          "Led the migration of the payments platform to event sourcing.")
ANSWERS_OK = {"work_authorised_in_india": True, "notice_days": 30, "can_work_from_location": True}
FEEDBACK = {"tech": "Solved the rate-limiter problem cleanly and explained the trade-offs. Could test edge cases more.",
            "design": "Designed a sensible booking pipeline with clear failure handling. Strong on idempotency.",
            "hm": "Owned the payments migration end to end and spoke clearly about mistakes made."}


def user(k, user_id):
    return next(u for u in k.users() if u["id"] == user_id)


def item_for(k, run_id, task=None, action=None):
    return next(i for i in k.queue.list("open", limit=2000) if i["run_id"] == run_id
                and (task is None or (i["packet"] or {}).get("task") == task) and (action is None or i["action"] == action))


def open_job(k, role="backend_engineer", grade="L4"):
    svc.ensure_tables(k)
    r = svc.raise_requisition(k, user(k, "USR-102"), {"role": role, "grade": grade, "headcount": 1, "reason": "new squad",
                                                     "panel": PANELS[role]})
    decide_open(k, action="headcount.approve", user="USR-114", run_id=r["run_id"])
    decide_open(k, action="headcount.approve", user="USR-104", run_id=r["run_id"])
    item = item_for(k, r["run_id"], task="publish_job_post")
    draft = svc.job(k, r["job_id"])["draft"]
    svc.staff_act(k, user(k, "USR-110"), item["id"], {"context_hash": item["context_hash"],
                                                     "values": {"title": draft["title"], "body": draft["body"].replace("rockstar ", "")}})
    return r["job_id"]


def applicant(k, job_id, name="Diya Raman", email="diya.raman@example.net", resume=STRONG, answers=ANSWERS_OK):
    return svc.apply(k, job_id, {"name": name, "email": email, "resume_text": resume, "answers": answers})


def run_of(k, app_id):
    return svc._run_ids(k, app_id)[0]


def to_shortlist(k, job_id, **kw):
    a = applicant(k, job_id, **kw)
    n = len(k.orchestrator.run(run_of(k, a["application_id"]))["inputs"]["questions"])
    svc.candidate_act(k, a["application_id"], a["access_code"], "screening_chat",
                      {"answers": [f"I built and ran this at work for three years; answer {i}." for i in range(n)]})
    item = item_for(k, run_of(k, a["application_id"]), task="shortlist")
    svc.staff_act(k, user(k, "USR-110"), item["id"], {"context_hash": item["context_hash"], "values": {"choice": "shortlist"}})
    return a


def to_interviews(k, job_id, slot="1", **kw):
    a = to_shortlist(k, job_id, **kw)
    svc.candidate_act(k, a["application_id"], a["access_code"], "pick_slot", {"slot": slot})
    return a


def give_feedback(k, app_id):
    for round_id, people in PANELS["backend_engineer"].items():
        svc.submit_feedback(k, user(k, people[0]), app_id, {"round": round_id, "comments": FEEDBACK[round_id],
                                                           "competencies": {c: 3 for c in _competencies(k, round_id)}})


def _competencies(k, round_id):
    return next(r["competencies"] for r in svc.pack(k).tables["interview_rounds"]["backend_engineer"] if r["round"] == round_id)


def to_offer_extended(k, job_id, ctc=1800000, note="", **kw):
    a = to_interviews(k, job_id, **kw)
    app = a["application_id"]
    give_feedback(k, app)
    decide_open(k, action="hire.final_decision", user="USR-102", run_id=run_of(k, app))
    decide_open(k, action="hire.final_decision", user="USR-103", run_id=run_of(k, app))
    item = item_for(k, run_of(k, app), task="draft_offer")
    svc.staff_act(k, user(k, "USR-110"), item["id"], {"context_hash": item["context_hash"],
                                                     "values": {"offer_ctc_inr": ctc, "start_date": "2027-01-18", "band_exception_note": note}})
    decide_open(k, action="hire.offer_approve", user="USR-103", run_id=run_of(k, app))
    decide_open(k, action="hire.offer_approve", user="USR-104", run_id=run_of(k, app))
    decide_open(k, action="hire.extend_offer", user="USR-103", run_id=run_of(k, app))
    return a


def onboarding_runs(k, employee_id):
    return k.store.query("SELECT id FROM workflow_runs WHERE workflow='onboarding' AND subject=?", (employee_id,))


# ── happy path ────────────────────────────────────────────────────────────────

def test_requisition_to_accepted_offer_starts_onboarding(kernel):
    job_id = open_job(kernel)
    a = to_offer_extended(kernel, job_id)
    app = a["application_id"]
    detail = svc.application_detail(kernel, app)

    # Screening: claims carry spans into the résumé; the rule score is arithmetic over them.
    claims = detail["claims"]["claims"]
    assert claims and all(detail["resume_text"][c["span"][0]:c["span"][1]] == c["quote"] for c in claims)
    assert detail["scorecard"]["score"] == 1.0 and detail["scorecard"]["must_have_met"] is True
    # The model saw a placeholder, never the name.
    extract = next(c for c in detail["model_calls"] if c["skill"].startswith("recruit.extract_claims"))
    assert "Diya" not in str(extract["payload"]) and "«PERSON_1»" in str(extract["payload"])

    # Interviews: one booking per round, each under its own candidate+round key.
    bookings = detail["schedule"]["bookings"]
    assert {b["round"] for b in bookings} == {"tech", "design", "hm"}
    assert all(b["key"] == f"rec:{app}:{b['round']}:interview:v1" for b in bookings)

    # The panel summary never carries a recommendation, even though the model offered one.
    summary = detail["panel_summary"]
    assert summary["points"] and "recommendation" in summary["ignored_fields"]
    assert all(not re.search(r"\bhire\b", p["text"], re.I) for p in summary["points"])

    svc.candidate_act(kernel, app, a["access_code"], "offer_response", {"response": "accept"})
    settle(kernel)
    assert svc.stage_of(kernel.orchestrator.steps(run_of(kernel, app)), kernel.orchestrator.run(run_of(kernel, app))) == "hired"
    employee = "EMP-R" + app.split("-")[1]
    assert len(onboarding_runs(kernel, employee)) == 1
    stamps = svc.status_view(kernel, app, a["access_code"])["decisions"]
    assert {"hire.final_decision", "hire.offer_approve", "hire.extend_offer", "shortlist"} <= {s["action"] for s in stamps}


# ── retry storms ──────────────────────────────────────────────────────────────

def test_offer_acceptance_under_a_5x_retry_storm_starts_exactly_one_onboarding(kernel):
    job_id = open_job(kernel)
    a = to_offer_extended(kernel, job_id)
    app = a["application_id"]
    results = [svc.candidate_act(kernel, app, a["access_code"], "offer_response", {"response": "accept"}) for _ in range(5)]
    assert [r["status"] for r in results] == ["submitted"] + ["already_done"] * 4
    threads = [threading.Thread(target=svc.ensure_onboarding, args=(kernel, app)) for _ in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    svc.sweep_handoffs(kernel)
    employee = "EMP-R" + app.split("-")[1]
    assert len(onboarding_runs(kernel, employee)) == 1
    accepted = [e for e in kernel.sor.events(app) if e["event"] == "hire.offer_accepted"]
    assert len(accepted) == 1


def test_applying_five_times_creates_one_application(kernel):
    job_id = open_job(kernel)
    ids = {applicant(kernel, job_id)["application_id"] for _ in range(5)}
    assert len(ids) == 1
    assert len(kernel.store.query("SELECT id FROM workflow_runs WHERE workflow='recruitment' AND subject=?", (ids.pop(),))) == 1


# ── people decide; the AI is refused ──────────────────────────────────────────

@pytest.mark.parametrize("action", ["hire.reject_candidate", "hire.extend_offer", "hire.final_decision"])
def test_ai_cannot_reject_decide_or_extend_an_offer(kernel, action):
    job_id = open_job(kernel)
    app = applicant(kernel, job_id)["application_id"]
    result = svc.ask_ai(kernel, user(kernel, "USR-110"), app, action)
    assert result["refused"] and result["status"] == 403 and "RESERVED" in result["reason"]


def test_ai_cannot_answer_the_offer_decision_in_the_queue(kernel):
    job_id = open_job(kernel)
    app = to_interviews(kernel, job_id)["application_id"]
    give_feedback(kernel, app)
    item = item_for(kernel, run_of(kernel, app), action="hire.final_decision")
    agent = Principal(id="agent:recruitment@v1", kind="agent", name="agent", on_behalf_of=kernel.principal("USR-110"))
    with pytest.raises(QueueError) as exc:
        kernel.queue.decide(item["id"], agent, "approve", context_hash_seen=item["context_hash"])
    assert exc.value.status == 403


def test_a_knockout_flags_but_the_agents_rejection_is_refused(kernel):
    job_id = open_job(kernel)
    app = applicant(kernel, job_id, answers={**ANSWERS_OK, "notice_days": 120})["application_id"]
    score = kernel.orchestrator.steps(run_of(kernel, app))["score"]["outputs"]
    assert score["knocked_out"] is True
    assert score["_proposals"][0]["action"] == "hire.reject_candidate" and score["_proposals"][0]["outcome"] == "refused"
    assert kernel.orchestrator.run(run_of(kernel, app))["status"] == "waiting"      # still open: a person decides


def test_proposed_rejection_needs_the_hiring_manager(kernel):
    job_id = open_job(kernel)
    a = applicant(kernel, job_id)
    app = a["application_id"]
    n = len(kernel.orchestrator.run(run_of(kernel, app))["inputs"]["questions"])
    svc.candidate_act(kernel, app, a["access_code"], "screening_chat", {"answers": ["I did this at work."] * n})
    item = item_for(kernel, run_of(kernel, app), task="shortlist")
    svc.staff_act(kernel, user(kernel, "USR-110"), item["id"], {"context_hash": item["context_hash"],
                                                               "values": {"choice": "reject", "reason": "No backend experience shown."}})
    reject = item_for(kernel, run_of(kernel, app), action="hire.reject_candidate")
    assert reject["approver_roles"] == ["hiring_manager"]
    with pytest.raises(QueueError):
        kernel.decide(reject["id"], "USR-110", "approve", context_hash=reject["context_hash"])
    kernel.decide(reject["id"], "USR-102", "approve", context_hash=reject["context_hash"])
    settle(kernel)
    assert svc.application_card(kernel, svc._app_row(kernel, app))["stage"] == "closed"
    assert len(kernel.mocks.by_reference("mail", f"rec:{app}:rejected:v1")) == 1


def test_staff_cannot_answer_the_candidates_own_task(kernel):
    job_id = open_job(kernel)
    app = applicant(kernel, job_id)["application_id"]
    item = item_for(kernel, run_of(kernel, app), task="screening_chat")
    with pytest.raises(QueueError) as exc:
        kernel.decide(item["id"], "USR-103", "submit", context_hash=item["context_hash"], values={"answers": []})
    assert exc.value.status == 403
    with pytest.raises(svc.RecruitmentError):
        svc.candidate_act(kernel, app, "wrong-code", "screening_chat", {"answers": []})


# ── fair hiring ───────────────────────────────────────────────────────────────

def test_a_rule_reading_a_prohibited_criterion_fails_to_load():
    raw = yaml.safe_load(Path("policies/recruitment.v1.yaml").read_text())
    bad = copy.deepcopy(raw)
    bad["derive"].append({"id": "RC-BAD", "name": "ko_age", "when": "check == 'screen'", "expr": "age > 45"})
    with pytest.raises(PackLoadError, match="prohibited criteria"):
        parse_pack(bad)
    parse_pack(raw)                                     # the real pack loads


def test_knockout_questions_and_criteria_are_never_prohibited_criteria(kernel):
    prohibited = set(kernel.registry.prohibited_criteria())
    tables = svc.pack(kernel).tables
    assert not prohibited & set(tables["knockout_questions"])
    assert not prohibited & {c["name"] for crit in tables["criteria"].values() for c in crit}


def test_a_claim_without_a_span_is_discarded():
    resume = "6 years building backend services at a fintech."
    kept, discarded = check_claims([
        {"criterion": "years_backend", "value": 6, "quote": "6 years building backend services"},
        {"criterion": "production_scale", "value": True},                                   # no quote, no span
        {"criterion": "languages", "value": ["rust"], "quote": "Rust expert"},              # not in the text
        {"criterion": "college_tier", "value": "tier-1", "quote": "6 years"},               # prohibited
    ], resume, {"years_backend", "production_scale", "languages"}, {"college_tier"})
    assert [c["criterion"] for c in kept] == ["years_backend"] and kept[0]["span"] == [0, 33]
    assert [d["reason"] for d in discarded] == ["no quote, so no evidence span", "quote not found word for word in the résumé",
                                                "prohibited criterion — never used"]


def test_screening_questions_never_touch_a_prohibited_criterion(kernel):
    job_id = open_job(kernel)
    v = svc.job(kernel, job_id)
    fair = kernel.registry.pack("fair_hiring", kernel.clock.today()).tables
    terms = blocked_terms(svc.pack(kernel).tables["question_never_asks"]["default"], fair["prohibited_criteria"].keys(),
                          fair["proxy_phrases"])
    limits = svc.pack(kernel).tables["screening_chat"]
    assert limits["min_questions"] <= len(v["questions"]) <= limits["max_questions"]
    again, dropped = check_questions(v["questions"], terms, 99)
    assert again == v["questions"] and not dropped
    assert any("family" in d["text"].lower() for d in v["questions_dropped"])       # the model's bad question was dropped


# ── interviews ────────────────────────────────────────────────────────────────

def test_double_booking_is_prevented(kernel):
    job_id = open_job(kernel)
    first = to_shortlist(kernel, job_id)
    second = to_shortlist(kernel, job_id, name="Arnav Ghosh", email="arnav.ghosh@example.net")
    # Both were offered the same free times before either booked. Both pick the first one.
    svc.candidate_act(kernel, first["application_id"], first["access_code"], "pick_slot", {"slot": "1"})
    svc.candidate_act(kernel, second["application_id"], second["access_code"], "pick_slot", {"slot": "1"})
    settle(kernel)
    open_bookings = [b for b in kernel.mocks.records("calendar", "booking") if b["status"] == "open"
                     and b["data"].get("candidate_ref") in (first["application_id"], second["application_id"])]
    assert {b["data"]["candidate_ref"] for b in open_bookings} == {first["application_id"]}
    failed = item_for(kernel, run_of(kernel, second["application_id"]))
    assert failed["kind"] == "failure" and "conflict" in str(failed["packet"]).lower()


def test_reschedule_cancels_the_old_slot_then_books_a_new_one(kernel):
    job_id = open_job(kernel)
    a = to_interviews(kernel, job_id)
    app = a["application_id"]
    old = svc.current_bookings(kernel, app)
    svc.reschedule(kernel, user(kernel, "USR-110"), app, "interviewer travelling")
    svc.candidate_act(kernel, app, a["access_code"], "pick_slot", {"slot": "1"})
    settle(kernel)
    new = svc.current_bookings(kernel, app)
    receipts = svc.cancellations(kernel, app)
    assert {r["booking_id"] for r in receipts} == {b["booking_id"] for b in old}
    statuses = {b["id"]: b["status"] for b in kernel.mocks.records("calendar", "booking")}
    assert all(statuses[b["booking_id"]] == "cancelled" for b in old)
    assert all(statuses[b["booking_id"]] == "open" for b in new) and {b["start"] for b in new} != {b["start"] for b in old}
    # The panel can still give feedback after the move.
    give_feedback(kernel, app)
    assert item_for(kernel, run_of(kernel, app), action="hire.final_decision")


# ── offers ────────────────────────────────────────────────────────────────────

def test_an_offer_outside_the_band_needs_an_exception_note(kernel):
    job_id = open_job(kernel)
    a = to_interviews(kernel, job_id)
    app = a["application_id"]
    give_feedback(kernel, app)
    decide_open(kernel, action="hire.final_decision", user="USR-102", run_id=run_of(kernel, app))
    decide_open(kernel, action="hire.final_decision", user="USR-103", run_id=run_of(kernel, app))
    item = item_for(kernel, run_of(kernel, app), task="draft_offer")
    body = {"context_hash": item["context_hash"], "values": {"offer_ctc_inr": 2600000, "start_date": "2027-01-18"}}
    with pytest.raises(svc.RecruitmentError, match="band-exception note"):
        svc.staff_act(kernel, user(kernel, "USR-110"), item["id"], body)
    body["values"]["band_exception_note"] = "Competing offer at 26 lakh; scarce payments skills."
    svc.staff_act(kernel, user(kernel, "USR-110"), item["id"], body)
    approve = item_for(kernel, run_of(kernel, app), action="hire.offer_approve")
    assert approve["approver_roles"] == ["hr_head", "finance_controller"]
    assert "outside the band" in approve["question"] and "Competing offer" in approve["question"]
    assert approve["packet"]["computed"]["check_offer"]["needs_band_exception"] is True


# ── approved headcount from workforce planning ────────────────────────────────

def test_approved_headcount_opens_one_requisition_without_asking_again(kernel):
    svc.ensure_tables(kernel)
    # Workforce planning records this once per approved request (key headcount:<request>:requisition:v1).
    kernel.sor.event("HCP-0901", "requisition.requested", {"request_id": "HCP-0901", "department": "ENG", "grade": "L4",
                                                           "headcount": 2, "reason": "B2B checkout squad", "quarter": "2027-Q1"},
                     "agent:workforce_request")
    waiting = [a for a in svc.approved_headcount(kernel) if a["request_id"] == "HCP-0901"]
    assert waiting and waiting[0]["role"] == "backend_engineer" and waiting[0]["grade"] == "L4"

    body = {"role": "backend_engineer", "grade": "L2", "headcount": 5, "headcount_request": "HCP-0901",
            "panel": PANELS["backend_engineer"]}
    results = [svc.raise_requisition(kernel, user(kernel, "USR-110"), body) for _ in range(5)]
    assert len({r["requisition_id"] for r in results}) == 1 and [r["duplicate"] for r in results] == [False] + [True] * 4
    run_id = results[0]["run_id"]
    assert kernel.orchestrator.steps(run_id)["approve_headcount"]["status"] == "skipped"
    assert not [i for i in kernel.queue.list("open", limit=2000) if i["run_id"] == run_id and i["action"] == "headcount.approve"]
    run = kernel.orchestrator.run(run_id)
    assert run["inputs"]["grade"] == "L4" and run["inputs"]["headcount"] == 2       # from the approval, not the form
    assert item_for(kernel, run_id, task="publish_job_post")
    assert not [a for a in svc.approved_headcount(kernel) if a["request_id"] == "HCP-0901"]

    with pytest.raises(svc.RecruitmentError) as exc:                                   # no approval, no shortcut
        svc.raise_requisition(kernel, user(kernel, "USR-110"), {**body, "headcount_request": "HCP-9999"})
    assert exc.value.status == 404


def test_a_requisition_started_with_a_made_up_approval_never_reaches_the_careers_page(kernel):
    svc.ensure_tables(kernel)
    run_id = kernel.orchestrator.start("recruitment_requisition", subject_id=None, principal=kernel.principal("USR-110"),
                                       inputs={"requisition_id": "REQ-0950", "job_id": "JOB-0950", "role": "data_analyst",
                                               "grade": "L3", "hiring_manager": "USR-102", "panel": PANELS["data_analyst"],
                                               "headcount_request": "HCP-FAKE"})
    with kernel.store.tx() as conn:
        conn.execute("INSERT INTO recruitment_requisitions VALUES (?,?,?,?,?,?,?,?,?,?)",
                     ("REQ-0950", "JOB-0950", run_id, "data_analyst", "L3", 1, "USR-102", '{}', "USR-110", kernel.clock.now_iso()))
    item = item_for(kernel, run_id, task="publish_job_post")
    kernel.decide(item["id"], "USR-110", "submit", context_hash=item["context_hash"], values={"title": "x", "body": "y" * 50})
    settle(kernel)
    view = svc.job(kernel, "JOB-0950")
    assert view["published"] is False and view["stage"] == "Headcount not verified"
    assert "JOB-0950" not in {j["job_id"] for j in svc.published_jobs(kernel)}


# ── API ───────────────────────────────────────────────────────────────────────

def _login(client, user_id):
    assert client.post("/api/auth/login", json={"user_id": user_id, "password": "demo1234"}).status_code == 200


def test_api_routes(tmp_path, monkeypatch):
    monkeypatch.setenv("SETU_VAR", str(tmp_path))
    monkeypatch.setenv("SETU_WORKER", "0")
    from apps.api import server
    server.holder.kernel = None
    with TestClient(server.app) as c:
        _login(c, "USR-3310")                                        # an employee can see the careers page
        jobs = c.get("/api/recruitment/careers").json()["jobs"]
        assert len(jobs) >= 2
        assert c.get("/api/recruitment").status_code == 403           # but not the pipeline
        r = c.post(f"/api/recruitment/careers/{jobs[0]['job_id']}/apply",
                   json={"name": "Test Person", "email": "test.person@example.net", "resume_text": STRONG,
                         "answers": ANSWERS_OK, "date_of_birth": "1990-01-01"})
        assert r.status_code == 200 and "date_of_birth" in r.json()["ignored_fields"]
        app, code = r.json()["application_id"], r.json()["access_code"]
        assert c.get(f"/api/recruitment/status/{app}?code={code}").json()["task"]["task"] == "screening_chat"
        assert c.get(f"/api/recruitment/status/{app}?code=nope").status_code == 403
        bad = c.post(f"/api/recruitment/careers/{jobs[0]['job_id']}/apply",
                     json={"name": "Real Person", "email": "someone@gmail.com", "resume_text": STRONG, "answers": ANSWERS_OK})
        assert bad.status_code == 422
        _login(c, "USR-110")
        over = c.get("/api/recruitment").json()
        assert len(over["requisitions"]) >= 3
        pipe = c.get(f"/api/recruitment/jobs/{jobs[0]['job_id']}").json()
        assert [col["stage"] for col in pipe["columns"]][:2] == ["applied", "screened"]
        assert c.get(f"/api/recruitment/applications/{app}").json()["claims"]["claims"]
        refused = c.post("/api/recruitment/ask-ai", json={"application_id": app, "action": "hire.reject_candidate"}).json()
        assert refused["refused"] is True
    if server.holder.kernel:
        server.holder.kernel.store.close()
    server.holder.kernel = None


# ── seed ──────────────────────────────────────────────────────────────────────

def test_seed_spreads_applicants_over_the_stages(kernel):
    svc.ensure_tables(kernel)
    stages = {}
    for row in kernel.store.query("SELECT * FROM recruitment_applications WHERE run_id IS NOT NULL"):
        stage = svc.application_card(kernel, row)["stage"]
        stages[stage] = stages.get(stage, 0) + 1
    assert sum(stages.values()) >= 24 and len(stages) >= 5
    assert len(svc.published_jobs(kernel)) == 2
    assert any(i["action"] == "hire.offer_approve" for i in kernel.queue.list("open", limit=2000))
    assert [b for b in kernel.mocks.records("calendar", "booking") if b["status"] == "open" and b["data"].get("candidate_ref")]
