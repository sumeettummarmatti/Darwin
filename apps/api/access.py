"""What the signed-in person may see, start and decide.

Being signed in is not enough to read other people's matters. Two policy packs say who may; this file only
applies them and holds no role names:

* ``rbac``: who sees every process, who owns one, what a person may see or start about themselves, and
  which people records are shown in full or in brief;
* ``decision_options``: which decisions the generic queue offers for a reserved action, and which step only
  the employee's own manager may take.

The kernel (``core/queue.py``) still enforces who may decide. ``decide_refusal`` gives the same answer before
the click, so a screen only offers Decide to people the queue will accept.

    viewer = Viewer(kernel, user)
    viewer.sees_run(run)          # may they know this process exists?
    viewer.queue_items("open")    # the items that are theirs to see
"""

from __future__ import annotations

from typing import Any

from apps.api.auth import AccessRefused
from core import org
from core.approvals import step_check
from core.audit import AuditEntry
from core.queue import QueueError

ALL_ITEMS = 1_000_000                 # the queue's own default limit would cut the list before it is filtered
STEP_PROGRESS = ("id", "title", "kind", "needs", "skill", "connector", "action", "deterministic", "model", "status",
                 "attempts", "human_touch", "scheduled_for", "started_at", "finished_at", "position", "run_id", "step_id")


def without_contents(run: dict[str, Any]) -> dict[str, Any]:
    """A run's row with what was typed into it and worked out from it left out."""
    return {**run, "inputs": {}, "facts": {}, "tags": []}


class Viewer:
    """One signed-in person, for one request."""

    def __init__(self, k: Any, user: dict[str, Any]):
        self.k = k
        self.id: str = user["id"]
        self.roles: list[str] = list(user.get("roles") or [])
        self.person_id: str | None = org.person_for_user(k, user)
        self.rbac = k.registry.pack("rbac", k.clock.today())
        self.full_access = any(r in self.rbac.tables["full_access_roles"] for r in self.roles)
        self.sees_everything = self._allowed("sees_all_runs", oversight=True)
        self._runs_with_my_items: set[str] | None = None

    def _allowed(self, output: str, **given: Any) -> bool:
        """True when the rbac pack says yes for any of this person's roles."""
        return any(self.rbac.evaluate({"role": role, **given}).outputs.get(output) for role in self.roles)

    # ── runs ──────────────────────────────────────────────────────────────────

    def sees_run(self, run: dict[str, Any]) -> bool:
        """May this person know the run exists? Needs its ``id``, ``workflow`` and ``subject``."""
        if self.sees_run_contents(run):
            return True
        if self.person_id and run["subject"] == self.person_id:
            return self._allowed("own_run_visible", own_run=run["workflow"])
        if self._runs_with_my_items is None:
            self._runs_with_my_items = {i["run_id"] for i in self.queue_items() if i["run_id"]}
        return run["id"] in self._runs_with_my_items

    def sees_run_id(self, run_id: str | None) -> bool:
        if self.sees_everything:
            return True
        run = self.k.store.one("SELECT id, workflow, subject FROM workflow_runs WHERE id=?", (run_id,)) if run_id else None
        return bool(run) and self.sees_run(run)

    def sees_run_contents(self, run: dict[str, Any]) -> bool:
        """Inputs, step results and history, not only progress."""
        return self.sees_everything or self._allowed("owns_run", run_of=run["workflow"])

    def progress_only(self, detail: dict[str, Any]) -> dict[str, Any]:
        """A run's detail for someone with a part in it: how far it is, and what they did. What they need to
        decide is in their own queue items, which the caller has already filtered."""
        return {**detail, "run": without_contents(detail["run"]),
                "steps": [{key: s[key] for key in STEP_PROGRESS if key in s} for s in detail["steps"]],
                "audit": [a for a in detail["audit"] if a["actor"] == f"human:{self.id}"],
                "model_calls": [], "objections": []}

    def require_may_start(self, workflow: str, subject: str | None) -> None:
        """Refuse (and log) starting a process this person may not start about this subject."""
        own = bool(subject) and subject == self.person_id
        if self._allowed("may_start_for_others", start_other=workflow) or (own and self._allowed("may_start_for_self", start_own=workflow)):
            return
        rule = "RBAC-009" if own else "RBAC-008"
        self.k.audit.append(AuditEntry(actor=f"human:{self.id}", action=f"run.start.{workflow}", kind="policy", outcome="refused",
                                       inputs={"workflow": workflow, "about_self": own}, policy_versions=[self.rbac.ref], rule_ids=[rule]))
        about = "about yourself" if own else "about someone else"
        raise AccessRefused(403, f"Your role can't start this process {about}. Rule {rule} in {self.rbac.ref}.",
                            {"rule": rule, "pack": self.rbac.ref})

    # ── queue items ───────────────────────────────────────────────────────────

    def queue_items(self, status: str | None = None) -> list[dict[str, Any]]:
        return [i for i in self.k.queue.list(status, ALL_ITEMS) if self.sees_item(i)]

    def sees_item(self, item: dict[str, Any]) -> bool:
        """HR sees every item. Others: what they decided, what is addressed to them, and open items with a step for them."""
        if self.full_access or any(a["by"] == self.id for a in item["approvals"]):
            return True
        packet = item["packet"]
        if set(packet.get("visible_to") or []) & set(self.roles):
            return True
        if item["status"] != "open":
            return False
        if packet.get("assignee_person"):
            return packet["assignee_person"] == self.person_id
        if item["kind"] == "reserved" and self.person_id and self._subject(item) == self.person_id:
            return False                          # a decision about you is not yours to read before it is made
        chain = packet.get("approver_chain")
        if chain and self.id in (chain.get("excluded_users") or []):
            return False
        steps = [(s["role"], s.get("users") or []) for s in chain["steps"]] if chain else [(r, []) for r in item["approver_roles"]]
        return any(self.id in named if named else role in self.roles and self._manager_rule_ok(item, role) for role, named in steps)

    def withhold(self, item: dict[str, Any]) -> dict[str, Any]:
        """Route-only matters: only the named role may read the words."""
        visible_to = set(item["packet"].get("visible_to") or [])
        if "matter_text" in item["packet"] and not visible_to & set(self.roles):
            item["packet"]["matter_text"] = "«withheld — visible only to " + ", ".join(sorted(visible_to)) + "»"
            item["redacted"] = True
        return item

    def annotate(self, item: dict[str, Any]) -> dict[str, Any]:
        """Add what the item offers (``decision_options``) and whether this person may decide it now."""
        refusal = self.decide_refusal(item)
        return {**item, "decision_options": self.options(item), "can_decide": refusal is None, "decide_refusal": refusal}

    # ── deciding ──────────────────────────────────────────────────────────────

    def options(self, item: dict[str, Any]) -> dict[str, Any] | None:
        """What policies/decision_options says about a reserved item; ``None`` for other kinds of item."""
        if item["kind"] != "reserved" or not item.get("action"):
            return None
        pack = self.k.registry.pack("decision_options", self.k.clock.today())
        decision = pack.evaluate({"action": item["action"]})
        return {**decision.outputs, "pack": pack.ref, "rule_ids": decision.rule_ids}

    def decide_refusal(self, item: dict[str, Any]) -> str | None:
        """Why this person may not decide this item now; ``None`` when the queue will accept them.
        Mirrors HumanQueue.decide (assignee, approval chain, roles), plus the own-manager rule."""
        if item["status"] != "open":
            return f"This is already {item['status']}"
        assignee = item["packet"].get("assignee_person")
        if assignee and self.k.principal(self.id).person_id != assignee:
            return "This task is addressed to another person"
        chain = item["packet"].get("approver_chain")
        refusal = step_check(chain, len(item["approvals"]), self.id, self.roles) if chain else None
        if refusal:
            return (refusal[0].upper() + refusal[1:]).replace("_", " ")
        roles, _ = self._next_step(item)
        if not chain and roles and not set(roles) & set(self.roles):
            return f"Only the {' or '.join(roles)} can decide this".replace("_", " ").replace("hr ", "HR ")
        return self._manager_refusal(item)

    def require_offered(self, item: dict[str, Any], decision: str) -> None:
        """Refuse (and log) a decision the pack does not offer (409) or that belongs to another manager (403).
        The kernel checks everything else. The browser is not the security boundary."""
        options = self.options(item)
        if not options or item["status"] != "open":
            return
        if decision not in options["options"]:
            why, status = (options.get("refusal") if decision == "reject" else None) or "That decision isn't offered for this item", 409
        else:
            why, status = self._manager_refusal(item), 403
        if not why:
            return
        self.k.audit.append(AuditEntry(actor=f"human:{self.id}", action=f"queue.decide.{item['action']}", kind="reserved",
                                       outcome="refused", run_id=item["run_id"], step_id=item["step_id"],
                                       policy_versions=[options["pack"]], rule_ids=options["rule_ids"],
                                       detail={"reason": why, "decision": decision, "status": status}))
        raise QueueError(why, status)

    def _next_step(self, item: dict[str, Any]) -> tuple[list[str], list[str]]:
        """(roles that may take the next approval, people an approval chain names for it)."""
        done = len(item["approvals"])
        chain = item["packet"].get("approver_chain")
        if chain:
            return [chain["steps"][done]["role"]], chain["steps"][done].get("users") or []
        entry = self.k.queue.registry.entries.get(item.get("action") or "") if item["kind"] == "reserved" else None
        if entry is not None and entry.mode == "sequential":
            return [item["approver_roles"][done]], []
        return item["approver_roles"], []

    def _manager_refusal(self, item: dict[str, Any]) -> str | None:
        """People an approval chain names are already the right ones; otherwise apply the own-manager rule."""
        roles, named = self._next_step(item)
        if named or all(self._manager_rule_ok(item, role) for role in roles):
            return None
        return "Only this person's own reporting manager can decide this"

    def _manager_rule_ok(self, item: dict[str, Any], role: str) -> bool:
        """For some actions "any manager" is not enough: the step belongs to the employee's own (decision_options)."""
        options = self.options(item)
        if not options or options.get("own_manager_role") != role:
            return True
        subject = self._subject(item)
        return bool(subject and self.person_id) and org.manager_of(self.k, subject) == self.person_id

    def _subject(self, item: dict[str, Any]) -> str | None:
        row = self.k.store.one("SELECT subject FROM workflow_runs WHERE id=?", (item["run_id"],)) if item["run_id"] else None
        return row["subject"] if row else None

    # ── receipts, people, history ─────────────────────────────────────────────

    def receipts(self) -> list[dict[str, Any]]:
        """A receipt keeps a full copy of what the decider saw, so others get only the ones they signed."""
        rows = self.k.queue.receipts(ALL_ITEMS)
        return [r for r in rows if self.sees_everything or r["approver"].get("id") == self.id][:100]

    def person_row(self, person: dict[str, Any]) -> dict[str, Any] | None:
        """A people record in full, in brief (no pay, no contact details), or not at all."""
        if self._allowed("people_full", people_kind=person["kind"]):
            return person
        if not self._allowed("people_brief", people_kind=person["kind"]):
            return None
        fields = self.rbac.tables["people_brief_fields"]["fields"]
        return {"id": person["id"], "kind": person["kind"], "display_name": person["display_name"],
                "attrs": {f: person["attrs"][f] for f in fields if f in person["attrs"]}}

    def follows(self, person_id: str, run_id: str) -> bool:
        """They lead this person, or have a part in this run."""
        return bool(self.person_id and org.is_above(self.k, self.person_id, person_id)) or self.sees_run_id(run_id)

    def history(self, entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """A person's history without matters still undecided or unpublished, or processes this viewer can't see."""
        if self.sees_everything:
            return entries
        private = tuple(self.rbac.tables["private_history"]["prefixes"])
        return [e for e in entries if not str(e["what"]).startswith(private)
                and (not e.get("run_id") or self.sees_run_id(e["run_id"]))]
