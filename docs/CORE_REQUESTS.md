# Requests for engine (core/) changes

Module work never edits `core/`. If a module seems to need an engine change, write it here and tell Sumeet.
Usually there's a way to do it with a workflow, a rules file or a skill instead; this list is where we find out.

| Date | Who | Module | What is needed | Why a workflow/rules/skill can't do it | Smallest change suggested | Status |
|---|---|---|---|---|---|---|
| 2026-12-19 | performance builder | performance | A step that waits for a named person's input (self review, feedback, acknowledgement), assigned to one person rather than a role | The engine pauses only for reserved decisions or clocks. Worked around with `perf.ask_person`, a deterministic skill that raises `needs_human(kind="person_task")` routed by `escalate_to_roles`; the route checks the employee owns the task, but the generic `/api/queue/{id}/decide` lets any `employee` answer any employee task | Optional `assignee: "{{subject.id}}"` on queue items, checked in `HumanQueue.decide` | open |
| 2026-12-19 | performance builder | performance | A step that starts another workflow (PIP outcome "exit" → involuntary exit) | No step kind starts a run. Worked around by recording one keyed `exit.involuntary_requested` lifecycle event (`pip-exit:{{subject.id}}:involuntary:v1`) for the exit line to pick up | `start_workflow:` step kind, keyed like a connector step so retries start one run | open |
| 2026-12-19 | performance builder | web | `ModulePage.icon` type rejects lucide icons (`size` is `string \| number` in lucide) | Shared type in `modules.ts`; cast in the performance entry | Type `icon` as `LucideIcon` or `ComponentType<any>` | open |
