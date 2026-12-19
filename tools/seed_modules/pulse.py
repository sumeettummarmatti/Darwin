"""Pulse survey demo data. SYNTHETIC: answers and comments were written for the demo.

* A closed survey for the Bengaluru entity (opened 40 days ago, open 7 days) with 9 responses, so results and the
  AI's comment themes show.
* An open survey for Engineering with 2 responses, so the screen shows "3 more responses needed". Rahul Menon
  (USR-3310, Engineering) has not answered it yet.
Runs after the org seed (alphabetical order), so departments and entities exist.
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from core import org

HR_HEAD = "USR-103"
CLOSED_QUESTIONS = [
    "I can manage my workload in normal working hours.",
    "I have the tools I need to do my job well.",
    "I know what is expected of me this quarter.",
    "I would recommend this company as a place to work.",
]
CLOSED_ANSWERS = [
    ([2, 4, 4, 4], "Weekend releases are wearing people out."),
    ([3, 3, 4, 4], "The VPN keeps dropping during the day."),
    ([2, 4, 5, 3], "Too much overtime before every deadline."),
    ([4, 2, 4, 4], "Laptops are old and slow to start."),
    ([3, 4, 3, 4], ""),
    ([2, 3, 4, 3], "Hours are long in peak season."),
    ([4, 4, 5, 5], "Good quarter, thanks to the team."),
    ([3, 2, 4, 4], "Need a faster booking engine for search."),
    ([5, 4, 4, 5], ""),
]
OPEN_QUESTIONS = [
    "This month my workload felt manageable.",
    "I get useful feedback from my manager.",
    "I feel comfortable raising concerns in my team.",
]


def seed(kernel: Any) -> dict[str, Any]:
    from apps.api.routes import _pulse_service as svc

    hr = next(u for u in kernel.users() if u["id"] == HR_HEAD)
    today = date.fromisoformat(kernel.clock.today())
    closed = svc.create(kernel, hr, {"title": "Bengaluru quarterly pulse", "audience_kind": "entity", "audience_id": "ENT-VTSL",
                                     "questions": CLOSED_QUESTIONS, "frequency": "quarterly", "open_days": 7,
                                     "idempotency_key": "seed:pulse:closed"},
                        opens_on=(today - timedelta(days=40)).isoformat())
    survey = svc._survey(kernel, closed["id"])
    people = [p for p in org.people_in(kernel, "ENT-VTSL") if p != "EMP-3310"]
    for person, (scores, comment) in zip(people, CLOSED_ANSWERS):
        svc.record_response(kernel, survey, person, scores, comment)
    svc.results(kernel, hr, closed["id"])                     # groups the comments once, as HR opening it would

    open_survey = svc.create(kernel, hr, {"title": "Engineering December pulse", "audience_kind": "department", "audience_id": "DEP-ENG",
                                          "questions": OPEN_QUESTIONS, "frequency": "monthly", "open_days": 7,
                                          "idempotency_key": "seed:pulse:open"},
                             opens_on=(today - timedelta(days=2)).isoformat())
    survey = svc._survey(kernel, open_survey["id"])
    engineers = [p for p in org.people_in(kernel, "DEP-ENG") if p != "EMP-3310"]
    for person, scores in zip(engineers, ([3, 4, 4], [2, 3, 4])):
        svc.record_response(kernel, survey, person, scores, "")
    return {"closed": closed["id"], "open": open_survey["id"]}
