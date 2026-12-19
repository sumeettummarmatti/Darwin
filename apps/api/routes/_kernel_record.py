"""Record what the signed-in person did, through the kernel, before a page saves its own row.

The executor checks their role and the emergency stop, uses the key so a retry records it once, and writes the history
entry. Call this first and save the row second: if saving fails, sending again finds the key done and only saves the row.
The payload is copied into the history log, so it carries references, never private text.
"""
from __future__ import annotations

from dataclasses import replace
from typing import Any

from core import org
from core.types import Principal, ProposedAction


class NotRecorded(Exception):
    pass


def acting(k: Any, user: dict[str, Any], person_id: str | None) -> Principal:
    """Who acts, when somebody does a thing for themselves. Staff are limited to the units they look after, and the kernel
    checks that on every action. Their own department may not be one of them: an HR partner for Engineering still sits in HR
    and still has to check in. So their own unit is added, but only when the record is their own."""
    who = k.principal(user["id"])
    if not person_id or person_id != who.person_id or not who.org_units:
        return who
    return replace(who, org_units=sorted({*who.org_units, k.sor.person(person_id)["attrs"].get("org_unit")} - {None}))


def record_own(k: Any, user: dict[str, Any], event: str, payload: dict[str, Any], key: str) -> None:
    me = org.person_for_user(k, user)
    if not me:
        raise NotRecorded("Your sign-in has no employee record, so this cannot be recorded.")
    done = k.executor.submit(ProposedAction(action="hr.self.record_event", connector="hr.self", connector_action="record_event", subject_id=me, idem_key=key,
                                            workflow=event.split(".")[0], args={"person_id": me, "event": event, "payload": payload}), acting(k, user, me), k.sor.subject_view(me))
    if not done.done:
        raise NotRecorded(f"Not saved: {done.reason}")
