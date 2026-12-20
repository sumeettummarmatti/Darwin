"""For the people around an interview: an interviewer's own list, fair feedback, and a preview of the offer.

* An interviewer sees the rounds they run and nothing else: no score, no pay, no other candidates.
* Nobody reads the other interviewers' feedback before writing their own, so the first opinion does not steer the rest.
* The preview is the workflow's own offer message, filled in. It cannot differ from what is sent, and it sends nothing.
"""
from __future__ import annotations

from datetime import date
from typing import Any

from apps.api.routes import _recruitment_service as hiring
from core.workflows import render

PREPARERS = {"talent_acquisition_lead", "hr_business_partner", "hr_head", "finance_controller"}      # who drafts or approves offers
HIDDEN = "You can read this once your own feedback is in."


def mine(k: Any, user: dict[str, Any]) -> dict[str, Any]:
    """Every booked round this person runs: feedback due first, then the next ones, then what is done."""
    pack, out = hiring.pack(k), []
    for row in k.store.query("SELECT id, run_id FROM recruitment_applications WHERE run_id IS NOT NULL"):
        run = k.orchestrator.run(row["run_id"])
        rounds = [r for r in pack.tables["interview_rounds"][run["inputs"]["role"]] if user["id"] in (run["inputs"]["panel"].get(r["round"]) or [])]
        if not rounds:
            continue
        booked = {b["round"]: b for b in hiring.current_bookings(k, row["id"])}
        written = {f["round"]: f for f in hiring.feedback_rows(k, row["id"])}
        is_open = k.orchestrator.steps(row["run_id"])["panel_feedback"]["status"] == "awaiting_human"
        for r in rounds:
            if r["round"] not in booked:
                continue
            slot, own = booked[r["round"]], written.get(r["round"])
            state = "done" if own else "closed" if not is_open else "next" if str(slot["start"])[:16] > k.clock.now_iso()[:16] else "due"
            out.append({"application_id": row["id"], "round": r["round"], "round_name": r["name"], "competencies": r["competencies"], "start": slot["start"], "end": slot["end"],
                        "candidate": k.sor.person(row["id"])["display_name"], "job_title": run["inputs"]["job_title"], "state": state, "comments": own["comments"] if own else None})
    order = {"due": 0, "next": 1, "done": 2, "closed": 3}
    return {"interviews": sorted(out, key=lambda i: (order[i["state"]], str(i["start"]))), "scale": pack.tables["competency_scale"]}


def without_others_feedback(detail: dict[str, Any], user: dict[str, Any]) -> dict[str, Any]:
    """The application as this person may read it: others' feedback is held back while theirs is missing."""
    written = {f["round"] for f in detail["feedback"]}
    owes = any(user["id"] in {p["id"] for p in people} and round_id not in written for round_id, people in detail["panel"].items())
    if not owes:
        return detail
    return {**detail, "panel_summary": None, "feedback": [{**f, "comments": HIDDEN, "competencies": {}} for f in detail["feedback"]]}


def offer_preview(k: Any, user: dict[str, Any], app_id: str, body: dict[str, Any]) -> dict[str, Any]:
    """The message the candidate would get for these numbers, and what the pay band says about them."""
    if not PREPARERS & set(user["roles"]):
        raise hiring.RecruitmentError("offers are prepared by recruiting and HR", 403)
    row = hiring._app_row(k, app_id)
    run = k.orchestrator.run(row["run_id"])
    try:
        pay, start = int(body.get("offer_ctc_inr") or 0), date.fromisoformat(str(body.get("start_date") or "")).isoformat()
    except ValueError:
        raise hiring.RecruitmentError("give the pay and a start date first", 422) from None
    if pay <= 0:
        raise hiring.RecruitmentError("give the pay and a start date first", 422)
    draft = {"offer_ctc_inr": pay, "start_date": start, **hiring.offer_words(pay, start)}
    send = next(s for s in k.registry.workflow(run["workflow"], run["version"]).steps if s.id == "send_offer")
    message = render({f: send.args[f] for f in ("subject", "body")}, {"inputs": run["inputs"], "subject": {}, "facts": run["facts"], "steps": {"draft_offer": draft}, "today": k.clock.today()})
    ruled = hiring.pack(k).evaluate({"check": "offer", "grade": run["inputs"]["grade"], "offer_ctc_inr": pay, "band_exception_note": str(body.get("band_exception_note") or "")})
    return {**message, "to": k.sor.person(app_id)["display_name"], "a_month": round(pay / 12), "outside_band": bool(ruled.outputs.get("needs_band_exception")), "problem": ruled.error}
