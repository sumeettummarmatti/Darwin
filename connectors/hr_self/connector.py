"""Self-service door into our own record. It can write only the events a person makes about themselves, and the result of
a request of theirs once somebody else has approved it. An approved event without the approver's name is refused."""

from typing import Any

from core.connectors_sdk import Connector, TransportError

OWN = {"attendance.in", "attendance.out", "leave.cancelled", "holiday.chosen", "payroll.declared",
       "letter.made", "succession.changed", "talent.placed", "award.nominated", "award.chosen", "award.gift_asked", "award.gift_given", "journey.started", "journey.ticked", "journey.stopped",
       "goal.updated", "goal.activity_added", "goal.activity_moved", "goal.handed_down",
       "feedback.named", "feedback.agreed", "feedback.removed", "feedback.taken_back", "feedback.given", "feedback.cannot",
       "handbook.published", "handbook.signed",
       "pay.budget_moved", "engagement.plan_made", "engagement.plan_moved", "approvals.handed_over", "approvals.taken_back",
       "team.second_manager_added", "team.second_manager_removed",
       "form.made", "form.closed", "form.sent", "form.finished"}
APPROVED = {"attendance.corrected", "expense.approved", "trip.approved", "pay.review_approved", "pay.extra_approved", "tax.proof_accepted",
            "shift.changed", "overtime.planned", "timesheet.approved", "form.approved", "day_off.given"}


class HrSelf(Connector):
    def execute(self, action: str, args: dict[str, Any], idem_key: str) -> dict[str, Any]:
        event = args.get("event")
        if action == "record_event":
            if event not in OWN | APPROVED:
                raise TransportError(f"'{event}' is not something a person records for themselves", status=403)
            if event in APPROVED and not (args.get("payload") or {}).get("approved_by"):
                raise TransportError(f"'{event}' needs the name of the person who approved it", status=403)
        return self.call(action, {**args, "reference": idem_key})


CONNECTOR = HrSelf
