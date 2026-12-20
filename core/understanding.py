"""What an informal message probably means, when the chat rules alone cannot tell.

The rules (the ``intents`` pack) read every message first. This adds a second look: a small local model says how close
the message is to example sentences, and the ``understanding`` pack decides what to do with those numbers:

* ``rule``     the rule's reading stands;
* ``guess``    the meaning is clear enough to answer, if answering only reads the person's own record;
* ``ask``      show the likely meanings as buttons;
* ``private``  it may be a complaint: stop, and offer the private routes. No language model sees it.

A guess never starts anything. The examples, the thresholds and the buttons are all in the pack.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from core.audit import AuditEntry

if TYPE_CHECKING:
    from core.kernel import Kernel
    from core.rules.packs import Decision

PACK = "understanding"


def second_look(kernel: "Kernel", actor: str, text: str, decision: "Decision") -> dict[str, Any]:
    """``do`` and, for a guess or a question, the likely ``meanings``, nearest first."""
    if not kernel.matcher.available:
        return {"do": "rule", "meanings": []}
    pack = kernel.registry.pack(PACK, kernel.clock.today())
    scores = kernel.matcher.scores(text, pack.tables["examples"])
    sensitive = pack.tables["sensitive"]
    ranked = sorted(scores, key=lambda m: scores[m], reverse=True)
    complaint = max(scores[m] for m in sensitive)
    other = max(s for m, s in scores.items() if m not in sensitive)
    facts = {"intent": decision.outputs.get("intent"), "rule": (decision.rule_ids or [None])[-1], "words": len(text.split()),
             "best": ranked[0], "score": scores[ranked[0]], "gap": round(scores[ranked[0]] - scores[ranked[1]], 4),
             "complaint": complaint, "complaint_lead": round(complaint - other, 4)}
    # The message may be a complaint, so only numbers and names of meanings are recorded, never the words.
    ruled = kernel.pdp.evaluate(PACK, facts, actor=actor, audit=False)
    kernel.audit.append(AuditEntry(actor=actor, action="intent.second_look", kind="policy", outcome=ruled.outputs["do"], tier=0, inr=0.0,
                                   policy_versions=[ruled.pack_ref], rule_ids=ruled.rule_ids, inputs=facts))
    return {"do": ruled.outputs["do"], "meanings": [m for m in ranked if m not in sensitive], "pack": pack,
            "rule_ids": ruled.rule_ids, "policy": ruled.pack_ref}


def buttons(look: dict[str, Any], limit: int = 3) -> list[dict[str, str]]:
    """The likeliest meanings as buttons. Pressing one says its plain sentence, which the rules then read."""
    table = look["pack"].tables["buttons"]
    return [dict(table[m]) for m in look["meanings"] if m in table][:limit] + [dict(b) for b in look["pack"].tables["always"]]
