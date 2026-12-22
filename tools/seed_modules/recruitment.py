"""Recruitment demo data. SYNTHETIC ONLY — fictional applicants, résumés and email addresses (example.net).

Three requisitions (two published jobs, one waiting for Finance) and 25 applicants spread over the pipeline.
Every stage is reached the real way: requisitions and applications go through the same service the API uses,
staff decisions are made through the kernel by the demo user who holds the role, and candidate answers go
through the candidate's own task with their access code. One interview is booked; one offer waits for approval.

Like the performance seed, it runs one day in the past so later queue items are always newer.
"""
from __future__ import annotations

import random
from datetime import date, timedelta
from typing import TYPE_CHECKING, Any

from apps.api.routes import _recruitment_service as svc

if TYPE_CHECKING:
    from core.kernel import Kernel

PANELS = {"backend_engineer": {"tech": ["USR-111"], "design": ["USR-114"], "hm": ["USR-102"]},
          "data_analyst": {"case": ["USR-111"], "hm": ["USR-102"]}}
FIRST = ["Aanya", "Vihaan", "Diya", "Reyansh", "Saanvi", "Ayaan", "Myra", "Advait", "Anika", "Krish", "Tara", "Zoya",
         "Rudra", "Meher", "Ira", "Kiaan", "Navya", "Arjun", "Riya", "Shaurya", "Prisha", "Atharv", "Kiara", "Dhruv", "Sara"]
LAST = ["Bhatt", "Chandra", "Dutta", "Iyer", "Jain", "Khanna", "Lal", "Mehra", "Naidu", "Oberoi", "Pandey", "Rao", "Sethi",
        "Tandon", "Uppal", "Vaid", "Wadhwa", "Yadav", "Zaveri", "Anand"]
CITIES = ["Bengaluru", "Pune", "Hyderabad", "Chennai", "Gurugram", "Kochi"]
BACKEND = [
    "{years} years building backend services for {where}. ",
    "Ran the {thing} at {n} million requests a day with p99 latency under {ms} ms. ",
    "Languages: {langs}. ",
    "Led the move of the payments platform to event sourcing. ",
    "Mentored three engineers and ran the on-call rota. ",
]
ANALYST = [
    "{years} years in analytics for {where}. ",
    "Wrote SQL models for revenue and cancellations every week. ",
    "Built the bookings dashboards used by the sales team. ",
    "Ran A/B test readouts for the search page. ",
]
WHERE = ["an online travel company", "a fintech start-up", "a logistics firm", "a hotel supply platform", "a retail chain"]
CHAT = ["At my last job I {did}. It cut the time we spent on it by about a third.",
        "I {did}, working with the product team every week. The hardest part was agreeing on what to measure.",
        "I would start by {did}, then write down what I learned for the team."]
DID = ["owned the booking service from design to production", "rebuilt our nightly data pipeline", "ran the incident reviews",
       "moved our reports to a shared dashboard", "fixed the slow search queries"]


def seed(kernel: "Kernel") -> dict[str, Any]:
    clock = kernel.clock
    clock.advance(-86400)
    try:
        return _seed(kernel)
    finally:
        clock.advance(86400)


def _seed(k: "Kernel") -> dict[str, Any]:
    svc.ensure_tables(k)
    rng = random.Random(7)

    def user(uid: str) -> dict[str, Any]:
        return next(u for u in k.users() if u["id"] == uid)

    def item(run_id: str, task: str | None = None, action: str | None = None) -> dict[str, Any]:
        return next(i for i in k.queue.list("open", limit=2000) if i["run_id"] == run_id
                    and (task is None or (i["packet"] or {}).get("task") == task) and (action is None or i["action"] == action))

    def decide(run_id: str, action: str, who: str) -> None:
        i = item(run_id, action=action)
        k.decide(i["id"], who, "approve", context_hash=i["context_hash"])

    def staff(run_id: str, task: str, who: str, values: dict[str, Any]) -> None:
        i = item(run_id, task=task)
        svc.staff_act(k, user(who), i["id"], {"context_hash": i["context_hash"], "values": values})

    # Interviewers' existing meetings, so free/busy has something to work around.
    today = date.fromisoformat(k.clock.today())
    for n, (who, hour) in enumerate([("USR-111", 10), ("USR-114", 11), ("USR-102", 14), ("USR-111", 15)]):
        for d in range(1, 8):
            day = (today + timedelta(days=d)).isoformat()
            k.mocks.handle("calendar", "book_slot", {"interviewers": [who], "start": f"{day}T{hour:02d}:00",
                                                     "end": f"{day}T{hour + 1:02d}:00", "title": "Team meeting",
                                                     "reference": f"seed:meeting:{n}:{d}"})

    # ── requisitions ──────────────────────────────────────────────────────────
    jobs = {}
    for role, grade, reason in [("backend_engineer", "L4", "Second payments squad for the new B2B checkout"),
                                ("data_analyst", "L3", "Weekly supplier performance reporting")]:
        r = svc.raise_requisition(k, user("USR-102"), {"role": role, "grade": grade, "headcount": 2 if role == "backend_engineer" else 1,
                                                       "reason": reason, "panel": PANELS[role]})
        decide(r["run_id"], "headcount.approve", "USR-114")
        decide(r["run_id"], "headcount.approve", "USR-104")
        draft = svc.job(k, r["job_id"])["draft"]
        # The recruiter removes the phrase the fair-hiring check flagged, then publishes.
        staff(r["run_id"], "publish_job_post", "USR-110", {"title": draft["title"], "body": draft["body"].replace("rockstar ", "")})
        jobs[role] = r["job_id"]
    waiting = svc.raise_requisition(k, user("USR-102"), {"role": "backend_engineer", "grade": "L5", "headcount": 1,
                                                         "reason": "Staff engineer for the fares platform", "panel": PANELS["backend_engineer"]})
    decide(waiting["run_id"], "headcount.approve", "USR-114")           # now waiting for Finance

    # ── applicants ────────────────────────────────────────────────────────────
    # Stage plan per job: how far each applicant gets.
    plan = {"backend_engineer": ["applied", "applied", "applied", "screened", "screened", "screened", "screened",
                                 "shortlisted", "shortlisted", "interview", "offer", "rejected", "applied", "screened"],
            "data_analyst": ["applied", "applied", "screened", "screened", "screened", "applied", "shortlisted",
                             "rejected", "screened", "applied", "applied", "offer_sent"]}
    made: dict[str, list[str]] = {}
    n = 0
    for role, stages in plan.items():
        for stage in stages:
            name = f"{FIRST[n % len(FIRST)]} {LAST[(n * 7) % len(LAST)]}"
            n += 1
            a = svc.apply(k, jobs[role], {"name": name, "email": f"{name.lower().replace(' ', '.')}@example.net",
                                          "resume_text": _resume(rng, role, name), "answers": _answers(rng, role, stage)})
            app, code = a["application_id"], a["access_code"]
            run_id = svc._run_ids(k, app)[0]
            made.setdefault(stage, []).append(app)
            if stage == "applied":
                continue
            questions = k.orchestrator.run(run_id)["inputs"]["questions"]
            svc.candidate_act(k, app, code, "screening_chat",
                              {"answers": [CHAT[i % 3].format(did=DID[(n + i) % len(DID)]) for i in range(len(questions))]})
            if stage == "screened":
                continue
            if stage == "rejected":
                staff(run_id, "shortlist", "USR-110", {"choice": "reject", "reason": "Must-have experience not shown in the résumé."})
                decide(run_id, "hire.reject_candidate", "USR-102")
                continue
            staff(run_id, "shortlist", "USR-110", {"choice": "shortlist", "reason": ""})
            if stage == "shortlisted":
                continue
            svc.candidate_act(k, app, code, "pick_slot", {"slot": "1"})
            if stage == "interview":
                continue
            for round_id, people in PANELS[role].items():
                comps = next(r["competencies"] for r in svc.pack(k).tables["interview_rounds"][role] if r["round"] == round_id)
                svc.submit_feedback(k, user(people[0]), app, {
                    "round": round_id, "competencies": {c: rng.choice([3, 3, 4]) for c in comps},
                    "comments": "Explained the booking-service design clearly and handled follow-up questions well. "
                                "Could go deeper on testing strategy."})
            decide(run_id, "hire.final_decision", "USR-102")
            decide(run_id, "hire.final_decision", "USR-103")
            staff(run_id, "draft_offer", "USR-110", {"offer_ctc_inr": 1950000 if role == "backend_engineer" else 1200000,
                                                     "start_date": "2027-01-18", "band_exception_note": ""})
            if stage == "offer":
                continue
            # One offer already approved and sent, so a demo can start at "the candidate says yes"
            # and follow the new hire through onboarding to their own first sign-in.
            decide(run_id, "hire.offer_approve", "USR-103")
            decide(run_id, "hire.offer_approve", "USR-104")
            decide(run_id, "hire.extend_offer", "USR-103")
    return {"requisitions": 3, "jobs": list(jobs.values()), "applicants": n,
            "by_stage": {s: len(v) for s, v in made.items()}}


def _resume(rng: random.Random, role: str, name: str) -> str:
    city = rng.choice(CITIES)
    where = rng.choice(WHERE)
    if role == "backend_engineer":
        years = rng.choice([2, 3, 4, 5, 6, 7, 8])
        parts = [BACKEND[0].format(years=years, where=where)]
        if rng.random() < 0.6:
            parts.append(BACKEND[1].format(thing=rng.choice(["fares API", "search service", "booking engine"]),
                                           n=rng.choice([5, 12, 40, 90]), ms=rng.choice([60, 90, 150])))
        parts.append(BACKEND[2].format(langs=", ".join(rng.sample(["Java", "Go", "Kotlin", "Python", "TypeScript"], 2))))
        parts += rng.sample(BACKEND[3:], 1)
    else:
        years = rng.choice([1, 2, 3, 4, 5])
        parts = [ANALYST[0].format(years=years, where=where)] + rng.sample(ANALYST[1:], rng.choice([1, 2, 3]))
    return f"{name}. Based in {city}. " + "".join(parts).strip()


def _answers(rng: random.Random, role: str, stage: str) -> dict[str, Any]:
    long_notice = stage in ("applied", "screened") and rng.random() < 0.2
    return {"work_authorised_in_india": True, "notice_days": 120 if long_notice else rng.choice([15, 30, 60]),
            "can_work_from_location": rng.random() > 0.1 or stage not in ("applied", "screened")}
