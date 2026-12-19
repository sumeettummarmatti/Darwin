"""Demo data for exit v2: nine exit cases in different states, made by running the real workflow.

Each case is played out on the platform clock: the seed moves the clock back, starts the case, lets people
decide and acknowledge on the days they would have, and puts the clock back where it was. So every timestamp,
receipt and audit entry is real, and the dashboard computes everything from them.

People are from the generated population (EMP-5031 onward, clear of the performance demo people); the story cast (Rahul, Meera, Tanvi) is left alone.
"""
from __future__ import annotations

from datetime import timedelta
from typing import Any

from apps.api.routes import _exit_v2_service as svc

MANAGER, HR, HR_HEAD, LEGAL = "USR-111", "USR-101", "USR-103", "USR-105"
TEAM_USER = {"clearance_it": "USR-109", "clearance_admin": "USR-112", "clearance_hr_ops": "USR-113", "payroll_sign_off": "USR-104"}

# (case, person, story). Days are relative to "now"; negative is the past. Each event is (day, what, details).
CASES: list[dict[str, Any]] = [
    {"person": "EMP-5031", "type": "voluntary", "lwd": -10, "story": "closed on time (day 2)",
     "events": [(-14, "accept", {}), (-12, "done", "clearance_it"), (-12, "done", "clearance_admin"),
                (-11, "done", "clearance_hr_ops"), (-8, "done", "payroll_sign_off"), (-8, "send_letters", {})]},
    {"person": "EMP-5032", "type": "voluntary", "lwd": -6, "story": "closed on time (day 1)",
     "events": [(-9, "accept", {}), (-8, "done", "clearance_it"), (-7, "done", "clearance_admin"),
                (-7, "done", "clearance_hr_ops"), (-5, "done", "payroll_sign_off")]},
    {"person": "EMP-5033", "type": "voluntary", "lwd": -12, "story": "F&F signed late (day 5): HR Ops was slow",
     "events": [(-16, "accept", {}), (-14, "done", "clearance_it"), (-14, "done", "clearance_admin"),
                (-8, "done", "clearance_hr_ops"), (-7, "done", "payroll_sign_off")]},
    {"person": "EMP-5034", "type": "voluntary", "lwd": -2, "story": "amber: HR Ops has not updated",
     "events": [(-6, "accept", {}), (-4, "done", "clearance_it"), (-3, "done", "clearance_admin")]},
    {"person": "EMP-5035", "type": "voluntary", "lwd": -4, "story": "breached: laptop not returned",
     "events": [(-7, "accept", {}), (-6, "done", "clearance_admin"), (-5, "done", "clearance_hr_ops"),
                (-4, "cant", ("clearance_it", "laptop_not_returned", ""))]},
    {"person": "EMP-5036", "type": "involuntary", "reason": "absconding", "lwd": -6,
     "note": "No attendance for 14 working days; two registered letters to the address on file returned undelivered.",
     "story": "breached: absconding, ID card and laptop not recovered",
     "events": [(-12, "terminate", {}), (-8, "done", "clearance_hr_ops"),
                (-6, "cant", ("clearance_it", "absconding", "")),
                (-5, "cant", ("clearance_admin", "employee_unreachable", ""))]},
    {"person": "EMP-5037", "type": "involuntary", "reason": "performance", "lwd": 14,
     "note": "Improvement plan from August to November closed with targets missed; two documented reviews with the manager.",
     "story": "waiting on Legal after the HR Head approved", "events": [(-1, "hr_head_only", {})]},
    {"person": "EMP-5038", "type": "voluntary", "lwd": -1, "story": "on time: waiting on Payroll",
     "events": [(-5, "accept", {}), (-3, "done", "clearance_it"), (-3, "done", "clearance_admin"), (-2, "done", "clearance_hr_ops")]},
    {"person": "EMP-5039", "type": "voluntary", "lwd": 6, "story": "before the last day: cards open in three days",
     "events": [(-1, "accept", {})]},
]


def seed(kernel: Any) -> dict[str, Any]:
    svc.ensure_tables(kernel)
    clock = kernel.clock
    home = clock.offset().total_seconds()
    start = clock.now()
    today = start.date()

    def move_to(day: int, hour: int = 10) -> None:
        """Put the platform clock at `day` days from the real "now", at `hour` UTC."""
        target = (start + timedelta(days=day)).replace(hour=hour, minute=0, second=0)
        clock.advance((target - clock.now()).total_seconds())

    def settle() -> None:
        for _ in range(30):
            if kernel.orchestrator.tick() == 0:
                return

    def decide(run_id: str, step: str, user: str, values: dict | None = None) -> None:
        item = kernel.queue.open_for_step(run_id, step)
        if item is None:
            raise RuntimeError(f"exit_v2 seed: nothing open at {step} for {run_id}")
        kernel.decide(item["id"], user, "approve", context_hash=item["context_hash"], values=values or {}, channel="seed")

    made = []
    try:
        for spec in CASES:
            lwd = (today + timedelta(days=spec["lwd"])).isoformat()
            first_day = spec["events"][0][0]
            move_to(first_day - 1 if spec["type"] == "voluntary" else first_day)
            hrbp = kernel.sor.person(spec["person"])["attrs"].get("hrbp_id", HR)
            case = svc.start_case(kernel, user_id=hrbp, person_id=spec["person"], exit_type=spec["type"],
                                  reason=spec.get("reason"), evidence_note=spec.get("note", ""), proposed_last_day=lwd,
                                  letter_text="I am resigning to take up another opportunity." if spec["type"] == "voluntary" else "")
            run_id = case["run_id"]
            for day, what, detail in spec["events"]:
                move_to(day)
                settle()
                if what == "accept":
                    decide(run_id, "accept_resignation", MANAGER)
                    decide(run_id, "accept_resignation", hrbp, {"last_working_day": lwd})
                elif what == "terminate":
                    decide(run_id, "terminate", HR_HEAD)
                    decide(run_id, "terminate", LEGAL, {"last_working_day": lwd})
                elif what == "hr_head_only":
                    decide(run_id, "terminate", HR_HEAD)
                elif what == "done":
                    svc.acknowledge(kernel, user_id=TEAM_USER[detail], case_id=case["id"], task=detail, outcome="done")
                elif what == "cant":
                    task, reason, text = detail
                    svc.acknowledge(kernel, user_id=TEAM_USER[task], case_id=case["id"], task=task, outcome="cant_complete",
                                    reason=reason, reason_text=text)
                elif what == "send_letters":
                    settle()
                    svc.send_letters(kernel, user_id=hrbp, case_id=case["id"])
                settle()
            made.append({"case": case["id"], "person": spec["person"], "story": spec["story"]})
    finally:
        clock.advance(home - clock.offset().total_seconds())
    settle()
    svc.sweep(kernel)          # today's reminders and escalations for the amber and breached cases
    return {"cases": made}
