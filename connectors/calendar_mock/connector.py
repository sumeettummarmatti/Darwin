"""Interview calendar adapter (mock). Only the kernel's executor calls it; skills never hold it.

* ``free_busy``   — read only: busy intervals per interviewer in a window.
* ``book_slot``   — one booking per idempotency key (the key is per candidate + round). The calendar
  refuses an overlap for any interviewer with a 409, so a race between two candidates books one.
* ``cancel_slot`` — the compensation for ``book_slot``; returns a cancellation receipt.
"""

from typing import Any

from core.connectors_sdk import Connector


class CalendarMock(Connector):
    def execute(self, action: str, args: dict[str, Any], idem_key: str) -> dict[str, Any]:
        if action == "free_busy":
            return self.call("free_busy", {"interviewers": args.get("interviewers") or [], "from": args.get("from"),
                                           "to": args.get("to")})
        if action == "book_slot":
            return self.call("book_slot", {**args, "reference": idem_key})
        if action == "cancel_slot":
            # As a step, args name the booking. As a saga compensation, the booking is the original record.
            booking_id = args.get("booking_id") or args.get("record_id")
            return self.call("cancel_slot", {"booking_id": booking_id, "reason": args.get("reason", "compensation"),
                                             "reference": idem_key})
        raise ValueError(f"unknown action {action}")

    def query(self, name: str, args: dict[str, Any]) -> Any:
        if name == "free_busy":
            return self.execute("free_busy", args, "")["busy"]
        return super().query(name, args)


CONNECTOR = CalendarMock
