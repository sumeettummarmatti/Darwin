"""Self-service door into our own record. It can write only the events a person makes about themselves."""

from typing import Any

from core.connectors_sdk import Connector, TransportError

EVENTS = {"attendance.in", "attendance.out", "leave.cancelled", "holiday.chosen"}


class HrSelf(Connector):
    def execute(self, action: str, args: dict[str, Any], idem_key: str) -> dict[str, Any]:
        if action == "record_event" and args.get("event") not in EVENTS:
            raise TransportError(f"'{args.get('event')}' is not something a person records for themselves", status=403)
        return self.call(action, {**args, "reference": idem_key})


CONNECTOR = HrSelf
