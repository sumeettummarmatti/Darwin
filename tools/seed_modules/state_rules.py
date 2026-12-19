"""Demo data for state rules: one Haryana resignation still serving notice, so a change to Haryana's F&F days
visibly moves its F&F due date on the Exit cases screen. SYNTHETIC (a generated employee).

Runs after the org seed (module seeds run in name order), so the person is placed in the Gurugram branch and
the approval chain names their manager and HR partner. Re-running changes nothing: an open case is reused and
only open approvals are decided.
"""
from __future__ import annotations

from typing import Any

from apps.api.routes import _exit_v2_service as exits

PERSON = "EMP-5017"          # Lavanya Mishra, Data & Analytics, Gurugram (Haryana)
STARTED_BY = "USR-101"       # Priya Raman, HR business partner for Data


def seed(kernel: Any) -> dict[str, Any]:
    if kernel.sor.person(PERSON) is None:
        return {"case": None}
    case = exits.start_case(kernel, user_id=STARTED_BY, person_id=PERSON,
                            letter_text="I am resigning to move closer to family. Thank you for everything.")
    for _ in range(4):                                  # one decision per step of the chain
        item = kernel.queue.open_for_step(case["run_id"], "accept_resignation")
        if item is None:
            break
        chain = item["packet"].get("approver_chain") or {}
        steps = chain.get("steps") or []
        done = len(item["approvals"])
        users = steps[done]["users"] if done < len(steps) else []
        if not users:
            break                                       # a step any role holder may take: leave it for the demo
        kernel.decide(item["id"], users[0], "approve", context_hash=item["context_hash"], channel="seed")
    for _ in range(30):
        if kernel.orchestrator.tick() == 0:
            break
    view = exits.case_view(kernel, exits._case_row(kernel, case["id"]))
    return {"case": view["id"], "person": PERSON, "last_working_day": view["last_working_day"], "fnf_due_on": view["fnf_due_on"]}
