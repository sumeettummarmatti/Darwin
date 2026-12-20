# Developer guide — adding a workflow without touching `core/`

This is the Round 2 developer guide and the script for the live extension test. It walks through a real addition that is in the repository: **leave encashment on exit, capped at thirty days, Finance sign-off above ₹50,000** (`workflows/leave_encashment.v1.yaml`, `policies/leave_encashment.v1.yaml`, commit `leave_encashment: add line cold with hrx`).

> **During the live extension test, don't press Reset.** Reset puts back every rule and workflow made live on screen. If it happens, the file is in `var/published/<time>/`: copy it back to `policies/` or `workflows/` and restart.

You will touch `workflows/`, `policies/` and `tests/`. You will not touch `core/`. If you think you need to, stop: that is a design finding to raise, not a change to make quietly.

---

## 0. The five extension points

| Point | Lives in | You write | The kernel derives |
|---|---|---|---|
| Workflow | `workflows/<name>.vN.yaml` | steps, dependencies, idempotency keys, reserved flags, budget | orchestration, retries, audit, metering, approvals |
| Policy pack | `policies/<name>.vN.yaml` | rules, derived values, guards, **tests** | evaluation, versioning, rule IDs in every audit entry |
| Reserved registry | `policies/reserved_decisions.vN.yaml` | which actions only a named human may decide | 403 for agents, approver routing, receipts |
| Skill | `skills/<dir>/manifest.yaml` + `handler.py` | declared inputs and outputs, tier, escalation trigger | PII minimisation, routing, metering, token scope |
| Connector | `connectors/<dir>/manifest.yaml` + `connector.py` | action → external call, read-back | outbox, retries, breaker, verification |

Most new lines are a workflow and a pack. Reuse `policy.compute` for anything a rule can decide.

## 1. Scaffold

```console
$ ./hrx scaffold workflow leave-encashment
hrx scaffold workflow leave-encashment
  ✓ workflows/leave_encashment.v1.yaml
  ✓ policies/leave_encashment.v1.yaml
  ✓ tests/workflows/leave_encashment.spec.yaml
  ℹ the pack ships with an empty tests: block — hrx validate will refuse it until you add tests
  ℹ review policies/reserved_decisions for the reserved action this line needs
```

## 2. Validate early — the pack is refused

```console
$ ./hrx validate
  ✗ [pack] policies/leave_encashment.v1.yaml (leave_encashment): pack has no tests — refusing to load
1 error(s)
```

This is deliberate. A rule without a test does not reach production.

## 3. Write the rules — in the pack, never in a prompt or an `if`

```yaml
pack: leave_encashment
jurisdiction: IN
version: 1
effective_from: 2026-01-01
owner: finance_controller
tables:
  cap_days: { default: 30 }
  finance_signoff_above_inr: { default: 50000 }
derive:
  - { id: LE-001, name: encashable_days, expr: "min(earned_leave_balance, lookup('cap_days', 'default'))" }
  - { id: LE-002, name: amount, expr: "round(basic_monthly / 26 * encashable_days)" }
  - { id: LE-003, name: needs_finance_signoff, expr: "amount > lookup('finance_signoff_above_inr', 'default')" }
guards:
  - { id: LE-G1, assert: "earned_leave_balance >= 0", error: "negative leave balance" }
tests:
  - { name: "capped at thirty days", given: { earned_leave_balance: 45, basic_monthly: 52000 },
      expect: { encashable_days: 30, amount: 60000, needs_finance_signoff: true } }
  - { name: "exactly ₹50,000 is not above the threshold", given: { earned_leave_balance: 25, basic_monthly: 52000 },
      expect: { amount: 50000, needs_finance_signoff: false } }
  - { name: "negative balances are refused", given: { earned_leave_balance: -2, basic_monthly: 52000 },
      expect_error: "negative" }
```

The expression language is a whitelist: arithmetic, comparisons, `and/or/not`, `x if c else y`, dotted dictionary access, and functions such as `min`, `max`, `round`, `lookup`, `get`, `days_between`, `add_days`, `completed_months`, `contains`. No comprehensions, no attribute access, no imports — they fail when the pack loads.

## 4. Write the workflow — and let the lint catch you

A first draft that pays money with no human gate:

```yaml
  - id: pay
    connector: payroll
    action: prepare_settlement           # declared money: true in the connector manifest
    needs: [compute]
    idempotency_key: "encash:{{subject.id}}:pay:v1"
```

```console
$ ./hrx validate
  ✗ governance lint C-MONEY leave_encashment@v1:pay: payroll.prepare_settlement moves money to or for a person
    and no reserved: step precedes it — comparable actions are reserved (payroll.sign_off / finance approval)
```

Add the reserved step. Its condition reads the pack's output; the threshold itself stays in the pack:

```yaml
  - id: finance_sign_off
    reserved: true
    action: payroll.sign_off                     # must exist in the reserved registry
    when: "steps.compute.needs_finance_signoff == True"
    needs: [compute]
    question: "Sign off a leave encashment of ₹{{steps.compute.amount}} ({{steps.compute.encashable_days}} days) for {{subject.display_name}}?"
    packet_from: [compute]

  - id: pay
    connector: payroll
    action: prepare_settlement
    needs: [compute, finance_sign_off]           # a skipped step counts as satisfied
    args: { employee_ref: "{{subject.id}}", leave_encashment: "{{steps.compute.amount}}", total: "{{steps.compute.amount}}",
            bank_account_token: "{{subject.bank_account_token}}" }
    idempotency_key: "encash:{{subject.id}}:pay:v1"
```

What validation enforces at load time, so you cannot ship it wrong:

- every side-effecting connector step has a templated, unique `idempotency_key` (add a `:vN` suffix);
- a `deterministic: true` step cannot use a model skill;
- no agent step may carry `approve`, `accept`, `reject_candidate`, `sign_off` or `decide`;
- every `reserved:` step names an action the registry knows; every `route_only:` step names a route-only action;
- `foreach:` steps key each item separately; dependencies exist and have no cycles; every template parses.

The governance lint adds what judgement says (money without a reserved step, irreversible without compensation, prompts that contain a rule, budgets, tier-0 share).

## 5. Test — golden runs and a retry storm

```console
$ ./hrx test --workflow leave_encashment --runs 6
  ✓ leave_encashment: 6/6 runs completed under an injected retry storm
  ✓ leave_encashment: no duplicate side effects (12 keyed effects verified by read-back)
  ✓ audit chain: 77 entries verified
pass
```

`hrx test` injects 500s on every external system, approves reserved decisions with simulated humans (labelled as such in each receipt), fast-forwards the clock past scheduled steps, and checks that no idempotency key produced more than one record in any system. Add a pytest for the behaviour you care about (`tests/workflows/test_leave_encashment.py`).

## 6. Run it

The new workflow appears in the console under **Workflows → Start a run** with no restart (`/api/runs` loads definitions from disk). It is metered, audited and governed like every other line.

---

## Adding a skill

```console
$ ./hrx scaffold skill payslip-explain
```

Rules for skills:

- Declare `inputs:` precisely. The PII proxy strips everything else before a model sees it; `ctx.input()` refuses undeclared fields.
- `kind: deterministic` skills cannot call `ctx.ask_model()`.
- Model skills declare `model_tier` (1 is the default), `escalate_to_tier` and an `escalate_when` expression over their structured output — a *measured* trigger, never "this seems hard". Tier 3 needs `tier3_opt_in` with a reason.
- Prompts are versioned files (`prompt.vN.md`). Never put a rule in a prompt; the lint flags "30 days"-shaped text.
- A handler gets a `SkillContext`: declared inputs, `policy()`, `ask_model()`, `propose()`, `needs_human()`, `challenge_rationales()`, `is_suppressed()`. No HTTP client, no database, no connector. Proposals go through the kernel and are limited to the step's `may_propose` list.
- Ship a `simulated.py` so the skill runs offline and in the bench.

## Adding a connector

```console
$ ./hrx scaffold connector expense-system
```

Declare each action's `side_effect`, `irreversible`, `money`, `compensation` and `capability` in the manifest. In `execute`, always pass the idempotency key to the system as its client reference: `read_back` uses it to verify post-state and to recognise a call that timed out after committing. Implement `prior_effects` if a duplicate is possible across different keys (Devil's Advocate uses it). Spares for the live test are pre-registered in `connectors/_spares/` (calendar, e-signature).

## Changing a policy safely

Draft the new version in the console (**Rules → Suggest a change**) and press **Check this change**. Gate B runs the pack's own tests, then generates every combination of its `adversarial:` input domains and checks its `properties:` hold; it shows what changes against the active version and proposes regression tests. Activation writes `policies/<name>.vN+1.yaml` and hot-reloads — only if gate B is clean.

## Changing the reserved list

**Safety controls → Only a person can do these → Edit the list**. The registry's own `tests:` must pass or the new version will not load (try adding `it.assets.allocate` without updating the test that says agents may allocate laptops).

## Editing on screen vs in files

| Change | Where |
|---|---|
| A rule (notice, leave, gratuity…) | On screen: **Rules → Suggest a change → Check this change → Make it live** (new version, tests and gate B must pass) |
| Who approves what | On screen: **Safety controls → Edit the list** (the list's own tests must pass) |
| Pause a workflow, skill or connector | On screen: **Safety controls → Emergency stop** |
| Add, remove or reorder workflow steps; make a step need approval | On screen: **Workflows → Edit this workflow → Add a block → Check this change → Make it live** (same checks as `hrx validate`, saved as a new version, no restart). Or edit `workflows/<line>.vN.yaml` and run `hrx validate && hrx test` |
| A new skill or connector | **File**: new folder under `skills/` or `connectors/` |

Example — add "collect issued materials" to exit, with no code:

```yaml
  - id: collect_materials
    title: Collect issued materials
    connector: it.ticketing
    action: open_ticket
    needs: [accept_resignation]
    args: { summary: "Collect issued materials from {{subject.display_name}} by {{facts.last_working_day}}" }
    idempotency_key: "exit:{{subject.id}}:materials:v1"
    compensation: close_ticket
```

Then add `collect_materials` to `mark_exited`'s `needs:`.

## Checklist before you open a PR

- [ ] `./hrx validate` green, `./hrx test --workflow <name>` green, `make test` green
- [ ] No file in `core/` changed (label the PR `service-line`; CI enforces it)
- [ ] Pack has tests; no rule in a prompt; no model in a deterministic step
- [ ] Reserved actions in the registry; idempotency keys on every side effect
- [ ] Synthetic data only, fixtures included

---

## Adding a whole module (Round 2)

A module (exit tasks, performance, recruitment, …) is the usual workflow + rules file + skill, plus its own API routes and screen.
None of these needs an edit to a shared file:

1. **API routes:** create `apps/api/routes/<module>.py` with `router = APIRouter(prefix="/api/<module>")`. The server loads it
   automatically, ahead of the web console. Use `from apps.api.routes import kernel` to reach the platform. See
   `apps/api/routes/modules.py` for the smallest example; `GET /api/modules` lists what loaded.
2. **Screen:** add `apps/web/src/pages/<Module>.tsx` and one entry in `apps/web/src/modules.ts`
   (`id`, `label`, `icon`, optional `group` and `roles`). The menu and page switch pick it up.
3. **Reserved decisions:** the Round 2 actions are already in `policies/reserved_decisions.v9.yaml`. Need a new one?
   Ask the owner of that file rather than adding a v6 in parallel.
4. **Engine:** if it seems to need `core/`, write it in `docs/CORE_REQUESTS.md` first.
5. **Who is asking:** every `/api/*` route sits behind sign-in. Take the signed-in person with
   `from apps.api.auth import current_user` and `user: dict = Depends(current_user)` (id, name, roles, org_units,
   person_id) instead of trusting a `user_id` in the request. A `user_id` that is still sent must match the session or
   the request is refused with 403. To keep a route from some roles, add it to `route_roles` in the next `policies/rbac.vN.yaml`.

## Sign-in and roles

- **Accounts:** the synthetic demo users in `data/seed/users.yaml`. One demo password for all of them, from
  `SETU_DEMO_PASSWORD` (default `demo1234`), held only as a PBKDF2 hash. The session is an HMAC-signed cookie
  (`SETU_SESSION_SECRET`, random per process if unset; 12 hours). Standard library only.
- **The guard** (`apps/api/auth.py`, an app-wide FastAPI dependency): no session → 401; a `user_id` that is not the
  session user → 403 (`session-wins`); a route in the rbac pack's `route_roles` that none of your roles may call → 403
  with `why: {rule, pack, needs_roles}`. Public: `GET /api/health`, `GET /api/auth/accounts`, `GET /api/auth/me`,
  `POST /api/auth/login`, `POST /api/auth/logout`. `tests/contract/test_auth.py` calls every `/api/*` route signed out
  and fails if a new one answers.
- **Pages and homes:** `policies/rbac.v6.yaml` has `page_roles` (built-in pages), `home_page` (where each role lands)
  and `full_access_roles` (HR sees everything). Module pages use their `roles` in `modules.ts`. A hidden page opened by
  link shows "Why can't I see this?" with the rule ID and pack version.
- **Switch user**, behind the **Demo** button (`POST /api/auth/switch`) signs in as another demo user without the password so judges can
  change roles quickly. Turn it off with `SETU_DEMO_SWITCH=0`. Basic auth at the proxy stays in front of all of this.


## Module: Performance

A full review cycle (goals → approval → self review and feedback → AI summary draft → manager rating → calibration → published rating → acknowledgement) and improvement plans (HR starts, check-ins booked automatically, people decide passed / extended / exit). Zero `core/` changes.

| File | What it is |
|---|---|
| `policies/performance.v1.yaml` | Cycle windows, rating scale and labels, goal rules (weights total 100, 3–7 goals, measure + due date), guideline distribution (shown, never enforced), recency check (flag above 60% of evidence in the last 42 days), PIP eligibility (final ≤ 2), length (60 days) and check-ins (every 14 days), phrases the summary may never use. 21 pack tests. |
| `workflows/performance_review.v1.yaml` | One run per employee per cycle. Reserved: `perf.goals_approve`, `perf.rate`, `perf.calibrate`, `perf.final_rating`. Keyed writes to `hr.record`. |
| `workflows/pip.v1.yaml` | Reserved `discipline.pip_initiate` and `perf.pip_outcome`; `foreach` check-ins on the calendar; review scheduled at the plan's end; "exit" records one keyed `exit.involuntary_requested` handover (no involuntary exit workflow exists yet; see `docs/CORE_REQUESTS.md`). |
| `skills/perf_feedback_summary/` | Tier-1 model skill. Every sentence must carry a source and span; code drops unspanned sentences, quotes not found in the source and anything that reads like a rating. Has `simulated.py`. |
| `skills/perf_goal_check/`, `perf_recency_check/`, `perf_pip_plan/` | Deterministic: code counts, the pack decides. |
| `skills/perf_ask_person/` | Deterministic: pauses the run for a person's input (`kind: person_task`). |
| `apps/api/routes/performance.py`, `apps/web/src/pages/Performance.tsx` | API and screen (My review, My team, Calibration, Improvement plans). |
| `tools/seed_modules/performance.py` | 12 people at every stage plus one PIP in progress, all reached through real kernel decisions. Seeds one day in the past so later items are always newer. |
| `tests/workflows/test_performance.py` | Happy path, AI refused every rating action, weights ≠ 100 refused by the pack, off-scale rating, unspanned and rating-like summary sentences dropped, publish under a 5x retry storm publishes once, check-ins under a timeout storm booked once each, PIP exit hands over exactly one exit (even across two plans). |

Wall-clock time: 02:13 to 02:32 IST on 2026-12-19 (about 19 minutes, including the merge of sign-in from `main`).

## Module: Exit v2 (clearance cards and the F&F clock)

Wall-clock time: about 21 minutes by the system clock (02:13 to 02:34 IST, 2026-12-19), plus two merges of `main`.

Files added: `workflows/exit.v2.yaml`, `policies/exit_clearance.v1.yaml`, `skills/exit_draft_letters/`,
`apps/api/routes/exit_v2.py` + `_exit_v2_service.py`, `tools/seed_modules/exit_v2.py`,
`apps/web/src/pages/ExitTasks.tsx`, `apps/web/src/pages/ExitCases.tsx` (registered in `modules.ts`), `tests/workflows/test_exit_v2.py`.
Changed: `tests/workflows/test_exit.py` and one chaos test now assert v2 steps (new runs pick the highest workflow version).

- Clearance cards are reserved steps (`exit.clearance_it/_admin/_hr_ops`): "Mark done" is a queue decision with a receipt.
  "Can't complete" is stored in the module's table with a reason from the pack, because the queue cannot hold "blocked".
- `payroll_sign_off` needs all three cards; email suspension runs automatically after IT confirms (v1 key kept).
- Involuntary: `discipline.terminate`, HR Head then Legal, always both. The pack has no switch for it on purpose.
- Reminders: `_exit_v2_service.sweep()` sends one mail per open card per day, key `exit:<case>:<task>:<kind>:<day>:v2`.
- PIP hand-off: `exit.involuntary_requested` events appear in **Start an exit** prefilled with reason *performance*.

## Module: Recruitment (requisition to offer)

TBO asked for AI in screening, candidate calls, shortlisting and interview scheduling. The AI drafts the job post and the
screening-chat questions, reads résumés (claims with character spans) and summarises written evidence. Rules score.
People approve headcount, publish, shortlist, reject, decide, approve and extend offers. Zero `core/` changes.

| File | What it is |
|---|---|
| `policies/recruitment.v1.yaml` | Stages and SLA days, role profiles and criteria (each names its `weight_rule`), lawful job-related knockouts (flags, never rejections), per-role score arithmetic, interview rounds and competencies, scheduling hours, pay bands, band-exception rule, words a screening question may never touch, phrases a summary may never use. Declares `prohibited_criteria`, so a rule reading one refuses to load. 15 pack tests. |
| `workflows/recruitment_requisition.v1.yaml` | Requisition → `headcount.approve` (dept head, then Finance) → AI job post + questions → a recruiter publishes. Headcount already approved in workforce planning (one keyed `requisition.requested` event) shows in the Hiring pipeline as **Approved headcount — open a requisition**: grade and number come from the approval, `headcount.approve` is skipped, and the `recruitment_headcount_links` primary key opens at most one requisition per event. A run claiming an approval with no matching event is never published. |
| `workflows/recruitment.v1.yaml` | One run per application: claims → rule score → screening chat (candidate's own task) → summary → person shortlists → `hire.reject_candidate` (hiring manager) or interviews (free/busy, 3 slots, candidate picks, one booking per round keyed `rec:<app>:<round>:interview:v1`) → panel feedback → summary → `hire.final_decision` → offer drafted and checked against the band → `hire.offer_approve` (HR Head, then Finance) → `hire.extend_offer` → candidate accepts → keyed `hire.offer_accepted`. |
| `workflows/recruitment_reschedule.v1.yaml` | New slots → candidate picks → cancel old bookings (receipts) → book new → mail. Keys carry the attempt number. |
| `connectors/calendar_mock/` (+ three ops in `mocks/tbo.py`) | `free_busy` (read), `book_slot` (refuses overlaps with 409), `cancel_slot` (compensation, returns a receipt). |
| `skills/recruit_*` | `draft_job_post`, `screen_questions`, `extract_claims`, `evidence_summary` (tier-1 models with simulators); `score`, `propose_slots` (deterministic). Person tasks reuse `perf.ask_person`; summaries reuse the performance sentence checker. |
| `apps/api/routes/recruitment.py` + `_recruitment_service.py` | API and logic. Candidates act on their own page with an access code; their tasks carry `assignee_person`, so staff cannot answer them. Onboarding starts once per accepted offer, guarded by the `recruitment_handoffs` primary key. |
| `apps/web/src/pages/Recruitment.tsx`, `Careers.tsx` | **Hiring pipeline** (requisitions, kanban per job, candidate page with "why this score", "what the model saw", chat, scheduler, panel feedback, offer, decision stamps) and **Careers** (jobs, apply, candidate status page). Linked from and to the FairHire **Hiring** page. |
| `tools/seed_modules/recruitment.py` | 3 requisitions (2 published, 1 waiting for Finance), 25 applicants across every stage, one interview booked, one offer waiting for approval. |
| `tests/workflows/test_recruitment.py` | Happy path to onboarding; offer acceptance under a 5x storm (plus 5 concurrent hand-offs) starts one onboarding; apply 5x = one application; AI refused reject/decide/extend; agent cannot decide queue items; knockout flags while the agent's rejection is refused; rejection needs the hiring manager; staff cannot answer the candidate's task; prohibited criterion fails to load; claim without a span discarded; screening questions checked against prohibited criteria; double booking prevented; reschedule cancels then books; out-of-band offer needs a note; API routes; seed spread. |

Wall-clock time: 02:50–03:05 IST reading the codebase, stopped by the usage limit, then about 06:35–07:15 IST building
and testing (2026-12-19), by the system clock.
## Module: Org (entities, directory, profile, org chart, importer)

A multi-entity organisation (company → legal entity → branch; departments; positions with grade and band) with a people
directory, a profile masked by role, an org chart and a CSV importer. **Touches `core/`** (permitted for this task), each in its
own commit: additive tables in `core/db.py`, `SystemOfRecord.place()` / `rename()` in `core/sor.py`, and the new helper module
`core/org.py`.

### Asking org questions from any module

```python
from core import org
org.manager_of(k, "EMP-3310")      # "EMP-2101"
org.chain_up(k, "EMP-3310")        # ["EMP-2101", "EMP-1114", "EMP-1001"]  (stops safely on a loop)
org.reports_of(k, "EMP-2101")      # direct reports;  org.all_reports_of(...) for every level
org.department_of / entity_of / branch_of / position_of(k, pid)   # dict rows
org.state_of(k, "EMP-3310")        # "Karnataka": the branch's state, for state-specific rules
org.people_in(k, "DEP-FIN" | "ENT-VTPL" | "BR-BLR")
org.is_above(k, manager_pid, pid)  # is this person in that manager's line?
org.person_for_user(k, user)       # signed-in user → employee ID (users.yaml person_id, else attrs.user_id)
org.place(k, pid, branch_id=..., department_id=..., title=..., grade=..., manager_id=..., actor=..., reason=...)
```

`place()` writes `org_placements` **and** the legacy attrs (`manager_id`, `manager_name`, `org_unit`, `location`, `grade`,
`role_title`) in one transaction, so workflows that read `subject.manager_id` or the access check on `org_unit` keep working.
Placing someone where they already sit writes nothing.

| File | What it is |
|---|---|
| `core/db.py` | `org_companies`, `org_entities` (synthetic PAN/TAN/PF numbers), `org_branches`, `org_departments` (`code` = the existing org_unit), `org_positions`, `org_placements`. |
| `core/sor.py`, `core/org.py` | Placement write with lifecycle event; read helpers above; idempotent upserts; `find_cycles()`. |
| `policies/org.v1.yaml` | Grade → band; which profile fields each role sees (`full` / `masked` / `hidden`), for self, line manager and by role. 13 pack tests. |
| `policies/rbac.v4.yaml` | v3 plus `POST /api/org/import/check|apply` for HR only. |
| `apps/api/routes/org.py` | `/api/org/structure`, `/people` (search + filters), `/people/{id}` (profile), `/people/{id}/reveal`, `/chart`, `/import/template|check|apply`. |
| `apps/api/org_import.py` | CSV parse, column mapping, validation with row numbers, dry run, all-or-nothing import, idempotency key. |
| `tools/seed_modules/org.py` | Voyagent Group: 3 entities, 5 branches, 8 departments, ~150 people. Existing IDs kept; staff accounts linked. |
| `data/import_template.csv` | 10 sample rows. |
| `apps/web/src/pages/People.tsx`, `OrgChart.tsx`, `PeopleImport.tsx` | Screens. |
| `tests/workflows/test_org.py`, `tests/contract/test_org_api.py` | Helpers and chain, seed keeps IDs, re-seed is a no-op, cycle detection (in-sheet and through existing people), every validation error by row, re-import updates never duplicates, 5x retry storm imports once, masking per role, reveal needs a tagged purpose and is audited (refusals too), importer HR-only. |

**Masking (DPDP).** No raw personal identifier is ever in a profile response. Managers don't see PAN, UAN, DOB, bank or personal
contact at all; HR sees them masked. Revealing a masked field needs a purpose and a reason: the vault refuses a purpose the field
isn't tagged for in `dpdp.v2.yaml`, and every reveal or refusal is an `org.reveal_field` audit entry plus a `pii.revealed` event on
the person's own record.

**Importer.** CSV only: `openpyxl` and `python-multipart` are not installed, so the browser reads the file and posts its text;
Excel users save as "CSV UTF-8". Errors (missing manager, reporting loops, unknown department/branch, duplicate ID, bad date,
unknown grade) block the whole sheet. Re-importing the same sheet reports `0 created, 0 updated, N unchanged`; a retried request
with the same idempotency key returns the first result. PAN/bank/phone-style columns are skipped and named in the report.

Wall-clock time: 02:36 to 06:55 IST on 2026-12-19, which includes a pause while the usage limit reset (active time not measured).

## Module: Reports

Standard reports computed from the database each time they are asked for, a filter builder, saved reports per user,
drill-down to rows and CSV for every table, and "ask a question" (the AI proposes a checked spec; it never sees data or
writes SQL). Zero `core/` changes.

| File | What it is |
|---|---|
| `policies/reports.v1.yaml` | The report catalogue (each report's groupings and filters: also the allow-list for "ask"), who may open reports, who sees names, `k_min` (5) and which reports suppress small groups (attrition, leave), approval age buckets. 13 pack tests. |
| `apps/api/routes/_org_dimensions.py` | **The one adapter** from a person to a dimension: `dimension_of(person, "department" / "location" / "grade")`, `label_of`, `in_scope`. Reports and workforce read people only through it, so the org model replaces it in one place. |
| `apps/api/routes/_reports_service.py`, `reports.py` | Eight reports (headcount; joiners and leavers by month; attrition; leave taken; exit F&F on time, from the exit_v2 module's cases; onboarding time to `record_ready`; open approvals by age; automation % and ₹ per process, from `core.metrics`), drill-down with names masked for non-HR roles, CSV, saved reports (`reports_saved` table, per user), `ask`. |
| `skills/report_query/` | Tier-1 model skill: inputs `args.question` and `args.allowed` only. `spec_check.py` is the code that accepts or refuses a spec (unknown report, extra keys such as `sql`, a filter the report doesn't take, a value that doesn't exist, a malformed date). `simulated.py` is a keyword matcher for the simulator. |
| `workflows/report_query.v1.yaml` | One model step, no side effects; the run gives the question an audit entry, a model-call record and a ₹ cost. |
| `tools/seed_modules/reports.py` | 12 synthetic past leavers (`RPT-L01`…) and 10 one-day leave bookings through the leave workflow. |
| `tests/workflows/test_reports.py` | Numbers match the record and change with it, drill rows match the count, department head scoped and names hidden, employee refused, small groups suppressed and unopenable, six bad specs refused, model output that is not an allowed spec refused (and the run endpoint refuses it too), the model payload carries only question + allow-list, CSV equals the screen, saving 5x keeps one entry, saved lists per user. |

Notes: a department head (org units ENG, DATA) sees only those departments; anyone with `org_units: ["*"]` sees all.
The report_query workflow is 0% tier 0 (it is one model step), which `hrx validate` lints as a warning; the spec check
runs as code inside the skill and again in the API before anything runs. Onboarding time is empty until an onboarding
run reaches `record_ready` (the seed does not start onboarding runs, so the bench is unaffected).

## Module: Workforce planning

| File | What it is |
|---|---|
| `policies/workforce.v1.yaml` | Synthetic plan per department per quarter (with a default), grade → band, ₹ per band per year, the grade a gap is costed at, who may ask / view, request size 1–10. Derives `planned`, `gap` (= planned − (actual − pending exits) − approved posts), `gap_cost_inr_per_year`, `request_cost_inr_per_year`. 12 pack tests. |
| `workflows/workforce_request.v1.yaml` | `cost` (policy.compute, tier 0) → `approve` (`headcount.approve`, reserved, dept head then finance) → `open_requisition`: one `requisition.requested` event on `hr.record`, key `headcount:<request>:requisition:v1`. |
| `apps/api/routes/_workforce_service.py`, `workforce.py` | Plan vs actual vs approved posts vs waiting requests per department; pending exits = active people with an `exit` run in progress; requests table keyed by the client's idempotency key (`HCP-1001`…); decide; "ask the AI to approve" (refused by the executor and by the queue); `GET /api/workforce/requisitions` for recruitment. |
| `tools/seed_modules/workforce.py` | One request from the Head of Engineering, waiting for approval. |
| `tests/workflows/test_workforce.py` | Happy path with two receipts and one handoff, finance can't approve first, gap counts pending exits and approved posts, 5x retry storm (service and API) makes one request and one handoff, repeated decide refused, re-sent handoff action stays one event, AI refused, over-limit / wrong role / other department refused, turned-down request hands over nothing. |

Handoff for recruitment: read `lifecycle_events WHERE event='requisition.requested'` (`person_id` is the request
number) or call `GET /api/workforce/requisitions`. No new reserved action and no rbac change were needed: the reserved
`headcount.approve` already existed, and both modules check their own roles from their packs.

Wall-clock time: 02:47 to 03:00 IST, then (after a usage-limit pause) 06:43 to 07:10 IST on 2026-12-19 (about 40 minutes of work, part of it waiting on stalled file reads during test runs).

## Module: Approval chains and state rules (`approvals`, `state_rules`)

**Approval chains.** The reserved registry says which roles must decide an action; that is the minimum.
`policies/approval_chains.v1.yaml` says who fills those roles for one employee (manager N levels up, head of
their department, their HR partner, a titled position, a named person, or any role holder), matched first-rule-wins
on department, legal entity, office, state, grade and amount, and may add steps (`skip_if_amount_under` for optional
ones). `core/approvals.py check_chains()` refuses at load (`hrx validate`, every reload) a chain that drops a
required role or makes it skippable. `approvers_for(k, action, person, requester)` resolves it; a reserved step's
packet carries `approver_chain` (pinned there) and `HumanQueue.decide` lets only the named person (or the role
holder, for a step that names nobody) take each step, never the subject or requester. No matching rule: behaviour
is exactly as before. Wired: leave manager approval, exit acceptance, offer approval, headcount (by its
`department` input), career moves and expenses (chain only; no workflow yet).

**State rules.** `policies/state_rules.v2.yaml`: earned/casual/sick leave, PF, gratuity years and F&F days for
Haryana, Karnataka, Maharashtra, Telangana, Delhi and Dubai (UAE law), checked by guards against statutory limits
that the screen cannot edit (clauses SR-C1…C5; a value below the floor fails the pack's tests). Resolved by the
branch's state (`org.state_of`). Exit v2's F&F target uses the version in force on the last working day
(`exit_clearance.v2` takes `fnf_days`), so a running F&F clock is pinned; new versions start today or later.
`leave.v2` reads a year's entitlement in the employee's state (`subject.work_state`) and sends a longer request to
the HR Head (`leave.in.v4` LV-000). Unknown state: the old defaults.

Core changes (one commit, `core:`): `core/approvals.py`; the chain check in `Registry.load`; chain enforcement in
`HumanQueue.decide`; `_run_reserved` attaches the chain; `_scope` adds `subject.work_state`.

Files: `policies/approval_chains.v1.yaml`, `policies/state_rules.v2.yaml`, `policies/exit_clearance.v3.yaml`,
`policies/leave.in.v4.yaml`, `workflows/leave.v2.yaml`, `apps/api/routes/{approvals,state_rules,_approvals_service,_state_rules_service}.py`,
`apps/web/src/pages/{ApprovalChains,StateRules}.tsx`, `tools/seed_modules/state_rules.py`,
`tests/workflows/test_{approvals,state_rules}.py`; edits to `_exit_v2_service.py`, `ExitCases.tsx`, `Packet.tsx`,
`Inbox.tsx`, `modules.ts`.

Wall-clock: started 07:10 IST, paused for a usage-limit reset around 08:40–10:35, finished about 11:30 IST
(roughly 2 h 30 min of work).
## Module: Speak up, Pulse surveys and My career (grievance, pulse, career)

Zero `core/` changes. Wall-clock time: 07:16 to 11:09 IST on 2026-12-19 by the system clock, including a long pause for a usage limit, a network drop and slow test runs under memory pressure.

| File | What it is |
|---|---|
| `policies/grievance.v1.yaml` | Speak-up categories and which door each goes through (POSH, bullying, safety, legal, whistleblowing → the existing route-only actions; general → anonymous), themes, k_min 5, smallest department recorded (10), theme confidence, max quotes. 19 pack tests. |
| `policies/pulse.v1.yaml` | k_min, ≤ 5 questions, 1–5 scale, frequency gaps per audience, open days, who runs surveys. 15 pack tests. |
| `policies/career.v1.yaml` | Paths (Engineer → Senior Engineer → Engineering Lead; Travel Ops Executive → Team Lead → Operations Manager), title mapping, minimum months, required skills, "nearly ready" band, which skill statuses count, fallback openings. 11 pack tests. |
| `skills/grievance_theme/` | Tier-1 model: a batch of name-free texts numbered 1..n → theme + sentiment from the allow-list. Has `simulated.py`. Used by Speak up and by pulse comments. |
| `skills/career_explain/` | Tier-1 model: friendly explanation + learning tip for a verdict the rules already reached; the verdict is echoed from the input, never taken from the model. |
| `workflows/feedback_theme.v1.yaml`, `career_explain.v1.yaml` | One-step model workflows (no side effects). |
| `workflows/career_move.v1.yaml` | readiness by rule → `career.approve_move` (reserved, reporting manager) → one keyed `career.move_approved` event → HR ops person task. |
| `apps/api/routes/grievance.py` + `_grievance_service.py` | Submit, receipt status, insights, replies, "You said, we did". |
| `apps/api/routes/pulse.py` + `_pulse_service.py` | Create, answer once, results. |
| `apps/api/routes/career.py` + `_career_service.py` | My career, skills, openings (recruitment's published jobs if any, else the pack), interest, team, decide, AI refusal demo. |
| `apps/web/src/pages/SpeakUp.tsx`, `FeedbackInsights.tsx`, `Pulse.tsx`, `Career.tsx` | Screens (registered in `modules.ts`). |
| `tools/seed_modules/grievance.py`, `pulse.py`, `career.py` | 41 feedback entries (team culture at exactly 4), one closed and one open survey, Rahul one skill away. |
| `tests/workflows/test_grievance.py`, `test_pulse.py`, `test_career.py` | POSH never calls a model, the stored row has no identifier, 4 hidden / 5 shown, narrowing refused, complementary suppression, retry storms, AI refused. |

**Anonymity design.** No person id, user id, IP, session or idempotency key is stored with an entry; only the day and
the legal entity, plus the department when it has ≥ 10 people (GR-007). Text passes the PII proxy (names of every
employee and staff account, emails, phones, ID numbers) before it is stored; the raw text never is. The receipt code is
derived from the client's random request key and only its hash is stored, so a retry returns the same code. Tables are
`WITHOUT ROWID` with random keys, so row order says nothing. Grouping runs in a batch when HR opens insights, with HR as
the run's principal, and is logged as one count, so neither a run nor an audit entry lines up with a submission.
A text that trips the chat route-only lexicon (harassment, bullying, fraud …) is refused under anonymous feedback and
pointed at the private door; it is never stored or sent to a model.

**Known limits (honest).** (1) Someone who can submit could add k_min − 1 entries to reveal a theme held by one real
entry; quotes then show that entry's words (not who wrote them). Rate-limiting per person would need a link we chose not
to store. (2) Quotes are name-free but can still be recognisable by content. (3) The proxy access log records IP and time
(see `CORE_REQUESTS.md`). (4) HRBPs see org-wide themes; scoping insights to their departments is not done.
(5) Pulse `pulse_taken` shows who took part (never what they answered).
## Module: Teams bot

| File | What it is |
|---|---|
| `apps/api/routes/teams.py`, `_teams_service.py` | `POST /api/teams/messages`: a Bot Framework `message` activity in, a reply activity out (text, plus an Adaptive Card with an "Open in HR Autopilot" link when the answer cites a source). Teams user → demo user from `data/seed/teams_users.yaml`; text goes to `core/intents.handle` with `channel="teams"`. Checks `SETU_TEAMS_SECRET` (503 unset, 401 wrong). Redelivered activities return the stored reply. `GET /api/teams/cards/{user_id}`: cards for open items addressed to a person (self, or HR per TM-005). `POST /api/teams/preview`: chat as the signed-in person through the same handler. |
| `policies/teams.v1.yaml` | `channel_may_decide.teams: false`, the decision words, which page an item opens on, who may preview others' cards. 13 pack tests. |
| `data/seed/teams_users.yaml` | Synthetic Teams object IDs → demo users. |
| `teams/manifest.json` | Teams app manifest template with placeholders. |
| `apps/web/src/pages/TeamsPreview.tsx` | Simulated Teams chat + "Cards waiting in Teams". |
| `tests/workflows/test_teams.py` | Secret refused, unlinked user, same answer as `/api/intent`, channel logged, "approve my leave" changes nothing, IT clearance card links out with no approve action, card privacy, 5x redelivery books once, preview as self, agent refused the clearance. |
| `docs/TEAMS.md` | Emulator, Azure registration, what is not supported. |

`apps/api/auth.py` gained `POST /api/teams/messages` in `PUBLIC_ROUTES` (separate commit): Teams has no browser
session, so the route checks its own secret. `tests/contract/test_auth.py` now also walks routers included by newer
FastAPI (`original_router`); before this it silently skipped every module route.

No new reserved action and no core change. Going live needs two core-side pieces, both in `docs/CORE_REQUESTS.md`:
Bot Framework JWT validation (fetches signing keys) and an outbound `teams_bot` connector for replies and proactive cards.

Wall-clock time: started 07:29 IST on 2026-12-19, stopped by a usage-limit pause and a lost worktree, finished 11:15 IST.
Active work was roughly an hour of that; the rest was the pause and stalled file reads.
