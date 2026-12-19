"""Approval chains screen: read the chains, test them on an employee, check an edit, make it live.

Resolution and the governance check live in the kernel (core/approvals.py); this file builds the screen's
data and writes a new `policies/approval_chains.vN.yaml` when HR makes an edit live. Same pattern as the
Workflows page: check first (the same checks as `hrx validate`), then make live as a new version.
Approvals already waiting keep the approvers they were given: the chain is part of their packet.
"""

from __future__ import annotations

import copy
import re
from datetime import date
from typing import Any

import yaml

from core import approvals, config, org
from core.audit import AuditEntry
from core.rules.packs import PackLoadError, PolicyPack, parse_pack

RULE_ID = re.compile(r"^AC-\d{3,4}$")
CHAIN_ID = re.compile(r"^[a-z][a-z0-9_]{1,40}$")


class ApprovalsError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def pack(k: Any) -> PolicyPack:
    try:
        return k.registry.pack(approvals.PACK, k.clock.today())
    except KeyError as exc:
        raise ApprovalsError("no approval chains are in force", 404) from exc


def can_edit(k: Any, user: dict[str, Any]) -> bool:
    roles = (pack(k).tables.get("editors") or {}).get("roles") or []
    return bool(set(user.get("roles") or []) & set(roles))


# ── reading ────────────────────────────────────────────────────────────────────

def _actions(k: Any, p: PolicyPack) -> list[dict[str, Any]]:
    """Every action a chain may be written for: the pack's actions plus every reserved decision."""
    meta = p.tables.get("actions") or {}
    reserved = k.registry.reserved
    names = list(meta) + [a for a in reserved.entries if a not in meta]
    out = []
    for name in names:
        entry = reserved.entries.get(name)
        out.append({"action": name, "label": (meta.get(name) or {}).get("label"),
                    "amount_unit": (meta.get(name) or {}).get("amount_unit"),
                    "required_roles": list(entry.approver_role) if entry else [],
                    "mode": entry.mode if entry else None, "reserved": entry is not None})
    return out


def _draft_of(p: PolicyPack) -> dict[str, Any]:
    """The pack as the editor sees it: ordered rules (match + chain) and chains."""
    rules = []
    for raw in p.raw.get("rules") or []:
        chain = str(raw.get("then", {}).get("chain", "")).strip("'\"")
        rules.append({"id": raw["id"], "label": raw.get("label", ""), "match": raw.get("match") or {}, "chain": chain})
    return {"rules": rules, "chains": copy.deepcopy(p.tables.get("chains") or {})}


def overview(k: Any) -> dict[str, Any]:
    p = pack(k)
    users = [{"id": u["id"], "name": u["name"], "roles": u.get("roles") or []} for u in k.users()]
    roles = sorted({r for u in users for r in u["roles"]})
    return {
        "ref": p.ref, "version": p.version, "effective_from": p.effective_from.isoformat(),
        "draft": _draft_of(p), "actions": _actions(k, p),
        "options": {
            "department": [{"id": d["id"], "name": d["name"]} for d in org.departments(k)],
            "entity": [{"id": e["id"], "name": e["name"]} for e in org.entities(k)],
            "branch": [{"id": b["id"], "name": b["name"]} for b in org.branches(k)],
            "state": sorted({b["state"] for b in org.branches(k) if b.get("state")}),
            "grade": sorted({pos["grade"] for pos in org.positions(k) if pos.get("grade")}),
            "position": sorted({pos["title"] for pos in org.positions(k)}),
            "roles": roles, "users": users, "approvers": list(approvals.APPROVERS),
        },
        "versions": [{"version": v.version, "effective_from": v.effective_from.isoformat()}
                     for v in sorted(k.registry.packs.get(approvals.PACK, []), key=lambda v: v.version)],
    }


def people(k: Any) -> list[dict[str, Any]]:
    """Everyone placed in the organisation, for the Test it picker (job information only)."""
    return [{"id": r["id"], "name": r["display_name"], "department": r["department"], "state": r["state"],
             "title": r["title"], "grade": r["grade"]} for r in org.directory_rows(k)]


def test_it(k: Any, action: str, person_id: str, requester: str | None = None, amount: float | None = None,
            p: PolicyPack | None = None) -> dict[str, Any]:
    """Who would approve ``action`` for this person, and the rule line that chose them."""
    if k.sor.person(person_id) is None:
        raise ApprovalsError("pick an employee from the list", 404)
    chain = approvals.approvers_for(k, action, person_id, requester, amount=amount, pack=p or pack(k))
    if chain is None:
        entry = k.registry.reserved.entries.get(action)
        return {"chain": None, "fallback": {"roles": list(entry.approver_role) if entry else [],
                                            "mode": entry.mode if entry else None, "registry": k.registry.reserved.ref}}
    return {"chain": chain, "fallback": None}


# ── changing ──────────────────────────────────────────────────────────────────

def _candidate(k: Any, draft: dict[str, Any]) -> dict[str, Any]:
    """Build the next pack version from the editor's draft. Shape problems raise; governance is check_chains'."""
    current = pack(k)
    raw = copy.deepcopy(current.raw)
    chains = draft.get("chains") or {}
    rules_in = draft.get("rules") or []
    for chain_id in chains:
        if not CHAIN_ID.fullmatch(str(chain_id)):
            raise ApprovalsError(f"chain name '{chain_id}' must be lowercase letters, digits and underscores")
    used = {r.get("id") for r in rules_in if RULE_ID.fullmatch(str(r.get("id") or ""))}
    next_n = max([int(i.split("-")[1]) for i in used] + [0]) + 1
    rules, seen = [], set()
    for rule in rules_in:
        rule_id = rule.get("id")
        if not RULE_ID.fullmatch(str(rule_id or "")) or rule_id in seen:
            rule_id = f"AC-{next_n:03d}"
            next_n += 1
        seen.add(rule_id)
        match = {key: value for key, value in (rule.get("match") or {}).items() if value not in (None, [], "")}
        if not match.get("action"):
            raise ApprovalsError(f"rule {rule_id} needs an action")
        rules.append({"id": rule_id, "label": rule.get("label") or "", "match": match,
                      "when": approvals.compile_match(match), "then": {"chain": f"'{rule.get('chain')}'"}})
    raw["rules"] = rules
    raw.setdefault("tables", {})["chains"] = chains
    raw["version"] = max(p.version for p in k.registry.packs[approvals.PACK]) + 1
    raw["effective_from"] = date.fromisoformat(k.clock.today())
    raw["tests"] = _tests_for(rules, k.registry.reserved)
    return raw


def _tests_for(rules: list[dict[str, Any]], reserved: Any) -> list[dict[str, Any]]:
    """One test per rule: facts that rule covers must reach it. A rule an earlier one always catches fails its
    test, so a dead rule is refused. Plus: an action no rule covers keeps the registry's roles."""
    tests = []
    for rule in rules:
        m = rule["match"]
        given: dict[str, Any] = {"action": m["action"]}
        for key in approvals.MATCH_KEYS:
            if m.get(key):
                given[key] = m[key][0]
        if m.get("amount_over") is not None:
            given["amount"] = float(m["amount_over"]) + 1
        tests.append({"name": f"{rule['id']} ({rule['label'] or m['action']}) can be reached", "given": given,
                      "expect": {"chain": rule["then"]["chain"].strip("'")}})
    covered = {r["match"]["action"] for r in rules}
    uncovered = next((a for a in reserved.entries if a not in covered), None)
    if uncovered:
        tests.append({"name": f"{uncovered} has no chain, so the registry's roles apply",
                      "given": {"action": uncovered}, "expect_error": "no rule matched"})
    return tests


def _validate(k: Any, raw: dict[str, Any]) -> tuple[PolicyPack | None, list[str]]:
    try:
        candidate = parse_pack(raw, f"approval_chains.v{raw['version']} (draft)")
    except PackLoadError as exc:
        return None, [str(exc)]
    return candidate, approvals.check_chains(candidate, k.registry.reserved)


def _impact(k: Any, candidate: PolicyPack) -> list[dict[str, Any]]:
    """Approvals waiting right now whose approvers the new chains would change. They keep the ones they have."""
    out = []
    for item in k.queue.list("open"):
        if item["kind"] != "reserved" or not item.get("run_id"):
            continue
        run = k.orchestrator.run(item["run_id"])
        meta = (candidate.tables.get("actions") or {}).get(item["action"]) or {}
        value = (run.get("inputs") or {}).get(meta.get("amount_input") or "")
        requester = run.get("principal") if meta.get("requester_is_principal") else None
        after = approvals.approvers_for(k, item["action"], run.get("subject"), requester,
                                        amount=value if isinstance(value, (int, float)) else None, pack=candidate)
        now = item["packet"].get("approver_chain")
        if _who(now, item) != _who(after, item):
            out.append({"queue_id": item["id"], "title": item["title"], "action": item["action"],
                        "employee": (item["packet"].get("subject") or {}).get("display_name") or run.get("subject"),
                        "now": _who(now, item), "after": _who(after, item)})
    return out


def _who(chain: dict[str, Any] | None, item: dict[str, Any]) -> list[str]:
    if chain is None:
        return [f"any {r.replace('_', ' ')}" for r in item["approver_roles"]]
    return [", ".join(s["names"]) if s["names"] else f"any {s['role'].replace('_', ' ')}" for s in chain["steps"]]


def check(k: Any, draft: dict[str, Any]) -> dict[str, Any]:
    raw = _candidate(k, draft)
    candidate, errors = _validate(k, raw)
    if errors:
        return {"ok": False, "errors": errors}
    return {"ok": True, "errors": [], "version": raw["version"], "rules": len(raw["rules"]),
            "impact": _impact(k, candidate)}


def activate(k: Any, user: dict[str, Any], draft: dict[str, Any]) -> dict[str, Any]:
    raw = _candidate(k, draft)
    candidate, errors = _validate(k, raw)
    if errors:
        return {"ok": False, "errors": errors}
    impact = _impact(k, candidate)
    path = config.POLICIES_DIR / f"{approvals.PACK}.v{raw['version']}.yaml"
    if path.exists():
        return {"ok": False, "errors": [f"{path.name} already exists: someone else made a change; reload and try again"]}
    header = (f"# Approval chains, version {raw['version']}: made live by {user['name']} on {k.clock.today()} from the "
              "Approval chains screen.\n# See approval_chains.v1.yaml for how chains, steps and rules work. Tests are one per "
              "rule (every rule can be reached).\n")
    path.write_text(header + yaml.safe_dump(raw, sort_keys=False, allow_unicode=True, width=120))
    reloaded = k.reload()
    if not reloaded["ok"]:
        path.unlink()
        return {"ok": False, "errors": ["the platform refused to load the new version"], "reload": reloaded}
    ref = candidate.ref
    k.audit.append(AuditEntry(actor=f"human:{user['id']}", action="approval_chains.make_live", kind="policy", outcome="ok",
                              policy_versions=[ref, k.registry.reserved.ref], rule_ids=[r["id"] for r in raw["rules"]],
                              detail={"path": str(path.relative_to(config.ROOT)),
                                      "waiting_items_kept": [i["queue_id"] for i in impact]}))
    return {"ok": True, "ref": ref, "path": str(path.relative_to(config.ROOT)), "impact": impact}
