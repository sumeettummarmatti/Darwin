"""Approval chains: who approves what, for which employee.

The reserved-decision registry (``policies/reserved_decisions.vN.yaml``) says **which roles** must decide
an action. That is the minimum, and no configuration can lower it. An approval chain
(``policies/approval_chains.vN.yaml``) says **who**: for one employee it names the people who fill
those roles (their manager two levels up, the head of their department, the Finance Controller), and it
may add steps (a department head for long leave in Sales). It can never drop a role the registry
requires: ``check_chains`` fails the pack at load time, so ``hrx validate`` and every reload refuse it.

    from core import approvals
    approvals.approvers_for(k, "leave.manager_approve", "EMP-3310", amount=7)
    # {"rule_id": "AC-010", "steps": [{"role": "reporting_manager", "users": ["USR-111"], "names": ["Rohan Das"], ...}], ...}

Rules are first match per action, on department, legal entity, branch, state, grade and amount. A rule
carries ``match:`` (what the Approval chains screen edits) and ``when:`` (what the rules engine and the
pack's own ``tests:`` evaluate); ``check_chains`` refuses a pack where the two disagree.

Nobody approves their own request: the employee the request is about (and, for actions whose
``requester_is_principal`` is set, whoever raised it) is never named, and ``HumanQueue.decide`` refuses
them even on a step any role holder may take. A named step that lands on them moves one manager up.

Where no rule matches an action, ``approvers_for`` returns ``None`` and the kernel behaves exactly as it
did before chains existed: the roles in the reserved registry, any holder.
"""

from __future__ import annotations

from typing import Any

from core import org
from core.reserved import ReservedRegistry
from core.rules.packs import PolicyPack

PACK = "approval_chains"
MATCH_KEYS = ("department", "entity", "branch", "state", "grade")
APPROVERS = ("manager", "department_head", "hrbp", "role", "position", "user")
# Who an approver kind is decided by. "org" kinds are filled by the org structure itself (being
# someone's manager *is* the reporting-manager role); "named" kinds must hold the step's role.
ORG_KINDS = ("manager", "department_head", "hrbp")


# ── the pack: compile and check ────────────────────────────────────────────────

def compile_match(match: dict[str, Any]) -> str:
    """The ``when:`` expression a rule's ``match:`` stands for. One spelling, so the check can compare."""
    parts = [f"action == {str(match['action'])!r}"]
    for key in MATCH_KEYS:
        values = match.get(key)
        if values:
            parts.append(f"{key} in {[str(v) for v in values]!r}")
    if match.get("amount_over") is not None:
        parts.append(f"amount > {match['amount_over']}")
    return " and ".join(parts)


def _norm(expression: str) -> str:
    return " ".join(str(expression).replace('"', "'").split())


def _rule_chain(pack: PolicyPack, rule: Any) -> str | None:
    expr = rule.then.get("chain")
    if expr is None:
        return None
    try:
        return str(expr.evaluate({}, {}))
    except Exception:  # noqa: BLE001 - a non-literal chain id is reported by check_chains
        return None


def check_chains(pack: PolicyPack, reserved: ReservedRegistry) -> list[str]:
    """Every reason this approval-chains pack may not load. Empty means it is fine.

    The governance rule: for an action in the reserved registry, the chain's steps that are never
    skipped must include every role the registry requires (in the registry's order when it says
    ``sequential``; at least one of them when it says ``any_of``). Extra steps are allowed.
    """
    errors: list[str] = []
    where = pack.ref
    chains = pack.tables.get("chains") or {}
    actions = pack.tables.get("actions") or {}
    if not isinstance(chains, dict):
        return [f"{where}: tables.chains must map a chain id to its steps"]
    raw_rules = {r.get("id"): r for r in pack.raw.get("rules") or []}

    for rule in pack.rules:
        raw = raw_rules.get(rule.id) or {}
        match = raw.get("match")
        if not isinstance(match, dict) or not match.get("action"):
            errors.append(f"{where} {rule.id}: needs a match: block naming its action")
            continue
        expected = compile_match(match)
        if rule.when is None or _norm(rule.when.source) != _norm(expected):
            errors.append(f"{where} {rule.id}: 'when' does not say the same as 'match' (expected: {expected})")
        chain_id = _rule_chain(pack, rule)
        if chain_id not in chains:
            errors.append(f"{where} {rule.id}: chain '{chain_id}' is not defined under tables.chains")
            continue
        if chains[chain_id].get("action") != match["action"]:
            errors.append(f"{where} {rule.id}: chain '{chain_id}' is for {chains[chain_id].get('action')}, not {match['action']}")

    for chain_id, chain in chains.items():
        action = chain.get("action")
        steps = chain.get("steps") or []
        if action in reserved.route_only:
            errors.append(f"{where} chain {chain_id}: {action} is route-only; nobody decides it, so it has no chain")
            continue
        entry = reserved.entries.get(action)
        if entry is None and action not in actions:
            errors.append(f"{where} chain {chain_id}: unknown action '{action}' (not reserved, not under tables.actions)")
        if not steps:
            errors.append(f"{where} chain {chain_id}: has no steps")
            continue
        for n, step in enumerate(steps, 1):
            errors += [f"{where} chain {chain_id} step {n}: {e}" for e in _step_problems(step)]
        if entry is None:
            continue
        firm = [s.get("role") for s in steps if s.get("skip_if_amount_under") is None]
        required = list(entry.approver_role)
        if entry.mode == "sequential":
            missing = _not_in_order(required, firm)
            if missing:
                errors.append(
                    f"{where} chain {chain_id}: {action} must be decided by {' then '.join(required)} "
                    f"({reserved.ref}); this chain leaves out {', '.join(missing)} or puts them out of order. "
                    "A chain may add approvers and name people, but never remove a required role.")
        elif not set(required) & set(firm):
            errors.append(
                f"{where} chain {chain_id}: {action} must be decided by one of {', '.join(required)} "
                f"({reserved.ref}); no step of this chain that always runs holds one of those roles.")
    return errors


def _step_problems(step: dict[str, Any]) -> list[str]:
    problems = []
    if not step.get("role"):
        problems.append("every step names the role it fills")
    kind = step.get("approver", "role")
    if kind not in APPROVERS:
        problems.append(f"approver must be one of {', '.join(APPROVERS)}")
    if kind == "manager" and not (isinstance(step.get("level"), int) and step["level"] >= 1):
        problems.append("a manager step needs level: 1 or more")
    if kind == "position" and not step.get("title"):
        problems.append("a position step needs the position title")
    if kind == "user" and not step.get("user"):
        problems.append("a named-person step needs the user")
    skip = step.get("skip_if_amount_under")
    if skip is not None and not isinstance(skip, (int, float)):
        problems.append("skip_if_amount_under must be a number")
    return problems


def _not_in_order(required: list[str], firm: list[str]) -> list[str]:
    """Required roles that do not appear in ``firm`` as an ordered subsequence."""
    missing, position = [], 0
    for role in required:
        try:
            position = firm.index(role, position) + 1
        except ValueError:
            missing.append(role)
    return missing


# ── people ────────────────────────────────────────────────────────────────────

def _users(k: Any) -> dict[str, dict[str, Any]]:
    return {u["id"]: u for u in k.users()}


def user_for_person(k: Any, person_id: str | None) -> str | None:
    """The sign-in of an employee, if they have one."""
    if not person_id:
        return None
    for user in k.users():
        if user.get("person_id") == person_id:
            return user["id"]
    person = k.sor.person(person_id)
    return (person or {}).get("attrs", {}).get("user_id")


def _person_of_user(k: Any, user_id: str | None) -> str | None:
    user = _users(k).get(user_id or "")
    return org.person_for_user(k, user) if user else None


def _name(k: Any, user_id: str) -> str:
    return (_users(k).get(user_id) or {}).get("name") or user_id


def _person_name(k: Any, person_id: str) -> str:
    return ((k.sor.person(person_id) or {}).get("display_name")) or person_id


def facts_for(k: Any, subject_person: str | None, requester_person: str | None = None,
              amount: float | None = None) -> dict[str, Any]:
    """What a chain rule matches on. The subject's placement; for someone not yet placed (a candidate),
    the requester's (the hiring manager's department and branch)."""
    anchor = subject_person if subject_person and org.placement(k, subject_person) else requester_person
    placement = org.placement(k, anchor) if anchor else None
    position = org.position_of(k, anchor) if anchor else None
    branch = org.branch_of(k, anchor) if anchor else None
    person = k.sor.person(anchor) if anchor else None
    return {
        "department": (placement or {}).get("department_id"),
        "entity": (placement or {}).get("entity_id"),
        "branch": (placement or {}).get("branch_id"),
        "state": branch["state"] if branch else None,
        "grade": (position or {}).get("grade") or ((person or {}).get("attrs") or {}).get("grade"),
        "amount": float(amount) if amount is not None else 0.0,
    }


# ── resolving one chain ────────────────────────────────────────────────────────

def approvers_for(k: Any, action: str, subject_person: str | None, requester: str | None = None, *,
                  amount: float | None = None, as_of: str | None = None,
                  pack: PolicyPack | None = None, facts: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """Who decides ``action`` for ``subject_person``, step by step, and the rule that chose them.

    ``requester`` is the user who raised the request; they are never named. Returns ``None`` when no
    chain applies (no pack, or no rule for these facts): the caller then uses the reserved registry.
    """
    if pack is None:
        try:
            pack = k.registry.pack(PACK, as_of or k.clock.today())
        except KeyError:
            return None
    requester_person = _person_of_user(k, requester)
    facts = {**facts_for(k, subject_person, requester_person, amount),
             **{key: value for key, value in (facts or {}).items() if value is not None}}
    decision = pack.evaluate({"action": action, **facts})
    chain_id = decision.outputs.get("chain") if decision.ok else None
    chain = (pack.tables.get("chains") or {}).get(chain_id) if chain_id else None
    if not chain:
        return None
    rule_id = decision.rule_ids[0]
    raw_rule = next((r for r in pack.raw.get("rules") or [] if r.get("id") == rule_id), {})

    excluded_people = {p for p in (subject_person, requester_person) if p}
    excluded_users = {u for u in (requester, user_for_person(k, subject_person)) if u}
    steps: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    named: set[str] = set()
    for n, spec in enumerate(chain.get("steps") or [], 1):
        floor = spec.get("skip_if_amount_under")
        if floor is not None and facts["amount"] < float(floor):
            skipped.append({"n": n, "role": spec["role"], "why": f"skipped: {facts['amount']:g} is under {floor:g}"})
            continue
        users, why = _resolve_step(k, spec, subject_person, facts, excluded_people, excluded_users, named)
        named.update(users)
        steps.append({"n": n, "role": spec["role"], "approver": spec.get("approver", "role"), "label": spec.get("label"),
                      "users": users, "names": [_name(k, u) for u in users], "why": why})
    if not steps:
        return None
    return {
        "action": action, "pack": pack.ref, "rule_id": rule_id, "rule_label": raw_rule.get("label"),
        "match": raw_rule.get("match"), "chain_id": chain_id, "chain_label": chain.get("label"),
        "facts": facts, "steps": steps, "skipped": skipped, "excluded_users": sorted(excluded_users),
    }


def _resolve_step(k: Any, spec: dict[str, Any], subject: str | None, facts: dict[str, Any],
                  excluded_people: set[str], excluded_users: set[str], named: set[str]) -> tuple[list[str], str]:
    """(named users, why). An empty list means any holder of the step's role (still never the requester)."""
    kind = spec.get("approver", "role")
    role = spec["role"]
    any_holder = f"any {role.replace('_', ' ')}"

    def usable(person_id: str | None) -> str | None:
        user = user_for_person(k, person_id) if person_id and person_id not in excluded_people else None
        return user if user and user not in excluded_users and user not in named else None

    def climb(start: list[str], first_why: str) -> tuple[list[str], str]:
        passed = []
        for person_id in start:
            user = usable(person_id)
            if user:
                return [user], first_why if not passed else f"{first_why}; {', '.join(passed)} could not, so the next manager up"
            passed.append(_person_name(k, person_id))
        return [], f"{first_why}: nobody eligible with a sign-in, so {any_holder} may decide"

    if kind == "manager":
        level = int(spec.get("level", 1))
        line = org.chain_up(k, subject) if subject and org.placement(k, subject) else []
        if len(line) < level:
            return [], f"no manager {level} level(s) up on record, so {any_holder} may decide"
        return climb(line[level - 1:], f"manager {level} level(s) up")
    if kind == "department_head":
        dept = org.department(k, facts.get("department"))
        head = (dept or {}).get("head_person_id")
        if not head:
            return [], f"the department has no head on record, so {any_holder} may decide"
        line = [head] + org.chain_up(k, head)
        return climb(line, f"head of {dept['name']}")
    if kind == "hrbp":
        person = k.sor.person(subject) if subject else None
        user = ((person or {}).get("attrs") or {}).get("hrbp_id")
        if user and user not in excluded_users and user not in named and role in (_users(k).get(user) or {}).get("roles", []):
            return [user], "the employee's HR business partner"
        return [], f"no eligible HR business partner on record, so {any_holder} may decide"
    if kind == "position":
        rows = k.store.query(
            "SELECT pl.person_id FROM org_placements pl JOIN org_positions pos ON pos.id = pl.position_id "
            "WHERE lower(pos.title) = lower(?) ORDER BY pl.person_id", (spec["title"],))
        users = [u for u in (usable(r["person_id"]) for r in rows) if u and role in _users(k)[u].get("roles", [])]
        if users:
            return users, f"whoever holds the {spec['title']} position"
        return [], f"nobody eligible holds the {spec['title']} position, so {any_holder} may decide"
    if kind == "user":
        user = spec["user"]
        if user in _users(k) and user not in excluded_users and user not in named and role in _users(k)[user].get("roles", []):
            return [user], "named in the chain"
        return [], f"the named person cannot take this step (not a {role.replace('_', ' ')}, or it is their own request), so {any_holder} may decide"
    return [], f"{any_holder} may decide"


def chain_for_run(k: Any, run: dict[str, Any], action: str, pack: PolicyPack | None = None) -> dict[str, Any] | None:
    """The chain for a workflow's reserved step: amount and requester as the pack's ``actions`` table says."""
    if pack is None:
        try:
            pack = k.registry.pack(PACK, k.clock.today())
        except KeyError:
            return None
    meta = (pack.tables.get("actions") or {}).get(action) or {}
    amount = None
    if meta.get("amount_input"):
        value = (run.get("inputs") or {}).get(meta["amount_input"])
        amount = float(value) if isinstance(value, (int, float)) else None
    requester = run.get("principal") if meta.get("requester_is_principal") else None
    facts = {}
    if meta.get("department_input"):            # e.g. a headcount request names the department it is for
        facts["department"] = department_id((run.get("inputs") or {}).get(meta["department_input"]), k)
    return approvers_for(k, action, run.get("subject"), requester, amount=amount, pack=pack, facts=facts)


def department_id(value: Any, k: Any) -> str | None:
    """A department given as its id (DEP-ENG) or its code (ENG)."""
    for dept in org.departments(k):
        if value in (dept["id"], dept["code"]):
            return dept["id"]
    return None


def step_check(chain: dict[str, Any], approvals_so_far: int, user_id: str, roles: list[str]) -> str | None:
    """Why this person may not take the next step of a chain; ``None`` when they may."""
    if user_id in (chain.get("excluded_users") or []):
        return "nobody approves their own request"
    steps = chain.get("steps") or []
    if approvals_so_far >= len(steps):
        return "every step of this approval is already done"
    step = steps[approvals_so_far]
    if step.get("users"):
        if user_id not in step["users"]:
            return f"this step is for {', '.join(step.get('names') or step['users'])}"
        return None
    if step["role"] not in roles:
        return f"next approval must come from role '{step['role']}'"
    return None
