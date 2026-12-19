"""Check a rule without writing private facts to the history log.

`pdp.evaluate` logs every fact it is given, which is right for most decisions. For a few (a private journey, a successor,
a raise, a tax choice) the facts themselves are the private part, and more people read the log than may see them. Here the
log still says who asked, which rules ran and how it ended, with only the facts the caller says are safe to show.
"""
from __future__ import annotations

from typing import Any

from core.audit import AuditEntry


def evaluate_quietly(k: Any, pack: str, facts: dict[str, Any], user: dict[str, Any], show: tuple[str, ...] = ()) -> Any:
    decision = k.pdp.evaluate(pack, facts, actor=f"human:{user['id']}", audit=False)
    k.audit.append(AuditEntry(actor=f"human:{user['id']}", action=f"policy.evaluate.{pack}", kind="policy", outcome="ok" if decision.ok else "violation",
                              inputs={f: facts[f] for f in show if f in facts}, policy_versions=[decision.pack_ref], rule_ids=decision.rule_ids,
                              detail={"not_logged": sorted(set(facts) - set(show))}))
    return decision
