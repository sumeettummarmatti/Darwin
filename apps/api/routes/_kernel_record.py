"""Record what the signed-in person did, through the kernel, before a page saves its own row.

The executor checks their role and the emergency stop, uses the key so a retry records it once, and writes the history
entry. Call this first and save the row second: if saving fails, sending again finds the key done and only saves the row.
The payload is copied into the history log, so it carries references, never private text.
"""
from __future__ import annotations

from typing import Any

from core import org
from core.types import ProposedAction


class NotRecorded(Exception):
    pass


def record_own(k: Any, user: dict[str, Any], event: str, payload: dict[str, Any], key: str) -> None:
    me = org.person_for_user(k, user)
    if not me:
        raise NotRecorded("Your sign-in has no employee record, so this cannot be recorded.")
    done = k.executor.submit(ProposedAction(action="hr.self.record_event", connector="hr.self", connector_action="record_event", subject_id=me, idem_key=key,
                                            workflow=event.split(".")[0], args={"person_id": me, "event": event, "payload": payload}), k.principal(user["id"]), k.sor.subject_view(me))
    if not done.done:
        raise NotRecorded(f"Not saved: {done.reason}")
