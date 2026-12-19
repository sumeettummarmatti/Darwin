"""Is this text about harassment, a grievance or wrongdoing? The chat's own wording rules decide (policies/intents).

Any page where people type freely asks this first, so a private matter never ends up in a ticket or on the feed.
"""
from __future__ import annotations

from typing import Any


def sounds_private(k: Any, text: str) -> bool:
    decision = k.registry.pack("intents", k.clock.today()).evaluate({"text": text.lower()})
    return decision.ok and decision.outputs.get("intent") == "route_only"
