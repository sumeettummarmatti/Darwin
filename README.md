# HR Autopilot

**An HR platform where the agents do the chasing, the kernel enforces the law, and you can prove what every workflow cost and who decided what.**

Built for *Building Software Faster — Challenge 2: an AI-native HR platform (TBO)*. Synthetic data only.

![Overview: measured cost, automation and refusals](docs/img/overview.jpg)

---

## Run it

```bash
make setup     # Python 3.12 venv + console dependencies
make up        # builds the console, seeds a synthetic dataset, serves everything on http://localhost:8000
```

or `make docker`. No API keys, no external services: the model provider defaults to an in-process simulated profile, so the demo is reproducible and nothing leaves the machine.

Open **Start here** in the console and press the buttons in order — it plays one week at TBO on the real screens.

**Sign in.** Every account is a fictional person from `data/seed/users.yaml` and they all share one demo password, read from `SETU_DEMO_PASSWORD` (default `demo1234`, shown on the sign-in page only while the default is in use; stored as a PBKDF2 hash, see `apps/api/auth.py`). What each person sees in the menu comes from `policies/rbac.v6.yaml` plus each module's `roles` in `apps/web/src/modules.ts`; the server refuses the data behind a hidden page too. `SETU_DEMO_SWITCH=0` removes the "Demo: switch user" dropdown.

| Demo account | Role | Good for |
|---|---|---|
| Deepa Krishnan (USR-103) | HR Head | Sees everything: Approval chains, State rules, calibration |
| Priya Raman (USR-101) | HR business partner | Exit cases, Reports, Feedback insights |
| Rohan Das (USR-111) | Engineering manager | Approves Rahul's resignation, rates his team |
| Vikram Shah (USR-104) | Finance controller | Payroll sign-off, offers, headcount |
| Ananya Rao (USR-110) | Talent acquisition lead | Hiring pipeline, Fair sourcing |
| Kabir Singh (USR-109) | IT lead | Exit tasks, Teams cards |
| Pooja Nair (USR-113) | HR operations | Import people, career moves |
| Sameer Kapoor (USR-114) | Head of Engineering | Workforce plan, department reports |
| Rahul Menon (USR-3310) | Employee | Chat, Speak up, Pulse, My career |

The full list (legal, DPO, ethics officer, admin, a new joiner) is in [docs/TRY_IT.md](docs/TRY_IT.md).

**Use real models (optional, one step):** paste a Groq key into **Safety controls → Real AI** on the website (it is checked with Groq first, kept only in the git-ignored `.env`, and never shown again), or put it in `.env` yourself (`cp .env.example .env`). If the key later expires or is revoked, the site asks for a new one and keeps running on the simulator meanwhile. HR Autopilot then runs every model step — including Devil's Advocate's reviewer — on Groq (`openai/gpt-oss-20b`, escalating to `openai/gpt-oss-120b` on a measured trigger; both Apache-2.0). Only tokenised synthetic payloads leave the machine; the Privacy page shows each one. Tests and `make bench` stay on the offline simulator unless you pass `python -m bench.run --profile groq`. The scripted behaviours listed in [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md) belong to the simulator; with Groq the model behaves as it will.

| Command | What it does |
|---|---|
| `make test` | 581 tests (test functions in `tests/`, counted with `grep -rh "def test_" tests \| wc -l`): policy packs, governance, golden runs, chaos, Hypothesis idempotency property, API contract, fault corpus, and one suite per module |
| `./hrx validate` | Schema, load-time invariants and the governance lint (Devil's Advocate gate C) |
| `./hrx test` | Replays synthetic runs under an injected retry storm; fails on any duplicate side effect |
| `make bench` | Every number in this README comes from here → [`bench/results/latest.md`](bench/results/latest.md) |
| `./hrx scaffold workflow <name>` | Starts a new service line without touching `core/` |

---

## What it is

Agents run routine HR work end to end. A governance kernel (**Gatekeeper**) sits between every agent intention and every real-world action. Humans own decisions with legal, financial or human consequences. A **Devil's Advocate** layer attacks plans before anything irreversible happens. Every step is priced, logged and replayable.

```
 Experience   web console · chat · Microsoft Teams bot · dashboard  ── one intent API
 Agents       skills: manifest + handler — NO network egress        ── propose, never act
 Gatekeeper        orchestrator · policy decision point · reserved gate  ── the only path out
              idempotency/outbox · PII proxy · router + cost meter
              hash-linked audit · kill switch · Devil's Advocate
 Data         system of record · policy packs · workflow defs · vault · connector SDK
 External     TBO mocks: ticketing · assets · access cards · directory · payroll · mail
```

**Every agent action walks the same path**, with no fast lane:

```
proposal → kill switch → Devil's Advocate (irreversible only) → policy + RBAC ∩ capability ∩ step scope + DPDP purpose
         → reserved? → HOLD for a named human (receipt with a hash of what they saw)
         → else: outbox → connector (same idempotency key on every retry) → read-back verify → audit (₹, model, rules)
```

![A run as a rail: blue stations are the agent's, maroon seals are a human's](docs/img/run-rail.jpg)

### Service lines, one kernel

| Line | What runs | Reserved (human) decisions |
|---|---|---|
| **Onboarding** (`workflows/onboarding.v3.yaml`) | Entitlements by rule; IT ticket, laptop, access card, email, payroll (tokens only), welcome mail, induction | Band exception; ID check when the model is unsure |
| **Exit** (`workflows/exit.v1.yaml`) | Notice + settlement by rule; scheduled deprovisioning; retention clocks | Accept resignation (manager → HRBP), notice buyout, payroll sign-off; grievance lines route-only |
| **Leave** (`workflows/leave.v1.yaml`) | Booked by rule within policy | Manager beyond the auto limit; HR Head above balance |
| **Helpdesk** (`workflows/helpdesk.v1.yaml`) | Record lookups at tier 0; policy answers cite clause + pack version | — |
| **Talent / FairHire** (`workflows/sourcing.v1.yaml`) | Lawful-basis gate, no-raid guard, span-backed claims, deterministic ICP score, gate-D bias flags | Campaign approval; rejection is reserved to the hiring manager |
| **Leave encashment** (`workflows/leave_encashment.v1.yaml`) | Added cold with `hrx` as live-extension rehearsal 1 | Finance sign-off above the pack's ₹50,000 threshold |
| **Probation confirmation** (`workflows/probation_confirmation.v1.yaml`) | Rehearsal 2: rule opens the review; registry v4 adds the reserved action | Reporting manager confirms or extends |

### Round 2 modules

Each module is a workflow and/or policy pack, a thin route in `apps/api/routes/`, and one screen registered in `apps/web/src/modules.ts`. Reserved actions are in `policies/reserved_decisions.v8.yaml`.

| Module | Workflows | Policy packs | Screens (`apps/web/src/pages/`) | Reserved (human) decisions |
|---|---|---|---|---|
| **Exit v2**: cases and clearance | `exit.v5.yaml` | `exit_clearance.v3.yaml` (v1 kept for replay) | `ExitCases.tsx`, `ExitTasks.tsx` | Accept resignation along the approval chain; IT, Admin, HR Ops clearance; involuntary exit (HR Head, then Legal); payroll sign-off |
| **Performance and PIP** | `performance_review.v1.yaml`, `pip.v1.yaml` | `performance.v1.yaml` | `Performance.tsx` | Rating, calibration, final rating, PIP outcome. The AI never rates anyone |
| **Org, directory, importer** | (none: system of record) | `org.v1.yaml`, `rbac.v6.yaml` | `People.tsx`, `OrgChart.tsx`, `PeopleImport.tsx` (importer: `apps/api/org_import.py`) | Viewing a hidden personal field needs a purpose and is logged |
| **Reports** | `report_query.v1.yaml` | `reports.v3.yaml` | `Reports.tsx` | None; groups under 5 people are hidden (RP-003) |
| **Workforce plan** | `workforce_request.v1.yaml` | `workforce.v1.yaml` | `Workforce.tsx` | Headcount (department head, then Finance) |
| **Recruitment and careers site** | `recruitment.v2.yaml`, `recruitment_requisition.v1.yaml`, `recruitment_reschedule.v1.yaml` | `recruitment.v1.yaml` | `Recruitment.tsx`, `Careers.tsx` (connector: `connectors/calendar_mock`) | Reject a candidate, final decision, offer approval, extend offer |
| **Approval chains** | (used by every reserved step) | `approval_chains.v1.yaml` (resolver: `core/approvals.py`) | `ApprovalChains.tsx` | A chain can never drop a role the reserved registry requires |
| **State rules** | `leave.v3.yaml`, `exit.v5.yaml` | `state_rules.v2.yaml`, `leave.in.v4.yaml`, `exit_clearance.v3.yaml` | `StateRules.tsx` | A change outside a statutory limit is refused with its clause (e.g. SR-C5) |
| **Anonymous feedback (Speak up)** | `feedback_theme.v1.yaml` | `grievance.v1.yaml` | `SpeakUp.tsx`, `FeedbackInsights.tsx` | POSH, grievance and whistleblower reports are route-only; themes under 5 people are hidden |
| **Pulse surveys** | `feedback_theme.v1.yaml` (comment themes) | `pulse.v1.yaml` | `Pulse.tsx` | None; results hidden below 5 answers |
| **Career paths** | `career_explain.v1.yaml`, `career_move.v1.yaml` | `career.v1.yaml` | `Career.tsx` | Internal move: the reporting manager, then the HR business partner (chain `career_default`) |
| **Microsoft Teams bot** | (reuses the chat intents) | `teams.v4.yaml` | `TeamsPreview.tsx`; app manifest `teams/manifest.json`; [docs/TEAMS.md](docs/TEAMS.md) | Nothing can be decided from Teams (TM-003); cards link back to the console |

### The everyday suite

Added on the same extension points. Rules sit in the packs named; every decision that matters still waits for a named person.

| Area | What people do there | Rule packs |
|---|---|---|
| **Time and leave** | Check in, fix a missed time, swap a shift, plan overtime, book leave on a calendar | `attendance`, `hours`, `leave_page`, `state_rules` |
| **Money** | Payslips, tax choices and proofs, expenses, trips, loans and bonuses; the monthly pay run Finance signs | `payroll.v3`, `pay_extras`, `tax_proofs`, `expenses`, `travel` |
| **Growth** | Goals with progress, one-to-ones, 360 feedback, talent review, successors, pay review | `goals`, `one_to_ones`, `feedback`, `talent_review`, `succession`, `pay_review` |
| **Help and company life** | Helpdesk tickets with files, letters, forms, policies to sign, the Together feed, awards, journeys, engagement | `tickets`, `letters`, `forms`, `handbook`, `together`, `awards`, `journeys`, `engagement` |
| **Running it** | Ready-made dashboards, stories, automations, keys for outside systems to read totals, who can see what | `dashboards`, `reports`, `automations`, `outside_access`, `rbac` |

---

## Measured results

From `make bench` (one deterministic week on the synthetic dataset, simulated provider at a declared rate card, simulated approvers labelled in every receipt). Full report: [`bench/results/latest.md`](bench/results/latest.md).

| Line | Completed / runs | ₹/run p50 | ₹/run p95 | No human touch | Tier-0 steps |
|---|---|---|---|---|---|
| Onboarding | 9 / 9 | ₹0.0047 | ₹0.0202 | 98% | 83% |
| Exit | 8 / 8 | ₹0.0049 | ₹0.0057 | 70% | 95% |
| Leave | 40 / 40 | ₹0.0000 | ₹0.0000 | 92% | 100% |
| Leave balance (chat) | 8 / 8 | ₹0.0000 | ₹0.0000 | 100% | 100% |
| Helpdesk | 16 / 16 | ₹0.0028 | ₹0.0278 | 100% | 0% |
| Sourcing | 1 / 1 | ₹0.0165 | ₹0.0165 | 91% | 91% |

- **Devil's Advocate fault corpus** (16 planted defects, 4 clean steps): the deterministic layer catches **88%** with **0 false alarms**. The model layer adds **nothing**, on the simulator or on Groq. It was shrunk twice: from every irreversible step to once per run when it measured 46% of run spend, then (commit `d0fe2e1`) to a measured trigger, after which it is asked on 2 of 20 corpus cases and on none of the bench's normal runs, where it costs **₹0**. See [docs/COST.md](docs/COST.md).
- **Projection** at assumed TBO volumes (placeholder until TBO shares figures): **₹6,511 / month** on the simulator profile, almost all of it the assumed hosting cost; inference is a few rupees.
- **Real models:** [`bench/results/groq.md`](bench/results/groq.md) is the same bench on Groq, run on 19 Dec: all 50 model calls were answered by Groq (44 by gpt-oss-20b, 6 by gpt-oss-120b), none by the simulator. Exit costs ₹0.0141 a run, onboarding ₹0.0397, a helpdesk answer ₹0.0090. Automation matches the simulator. Exit fell from 81% when exit v2 added three department clearances that people sign off (IT, Admin, HR Ops); no exit was sent to a person because the AI was unsure.
- **Groq's free tier allows 100 requests a day per model.** Past that, or when Groq is slow, the platform answers from the simulator at once and records why on each call; use a paid Groq tier for a busy day.
- **Newer lines** are measured on their own small sample cases, in a second table of [`latest.md`](bench/results/latest.md): for example a pay run 75% without a human touch at ₹0.0000, a recruitment run 68% at ₹0.0203, a performance review 45% at ₹0.0100. People decide ratings, pay and offers, so those lines are meant to score lower.
- Rupee figures are only as real as the rate card in `config/routing.yaml`. Point it at a real OpenAI-compatible endpoint and re-run `make bench`.

---

## How the brief's objectives are met

| # | Objective | Mechanism | Where to look | Proof |
|---|---|---|---|---|
| 1 | Automate end to end | Durable orchestrator, connectors, scheduled steps, fan-out | `core/orchestrator.py`, `workflows/` | Overview "no human touch", drillable to each human step |
| 2 | Platform, not point solution | Five extension points, `hrx`, load-time validation | `workflows/ skills/ connectors/ policies/` | FairHire and leave-encashment commits touch no `core/` file; Round 2's eleven scoped `core:` commits are listed with reasons (below) |
| 3 | Humans on decisions that matter | Reserved registry as config; `may_never` verbs fail at load; agents get 403 | `policies/reserved_decisions.v8.yaml`, `core/reserved.py` | Safety controls → Run the test |
| 4 | Comply by design | Versioned packs with tests; refuse to load untested; gate B property testing | `policies/`, `core/rules/` | Rules → Suggest a change → Check this change |
| 5 | Clean system of record | Employment spells, PII rows with purpose + retention, hash-linked audit | `core/sor.py`, `core/audit.py` | History log → Secretly edit an old entry |
| 6 | Fail safely | Idempotency keys, outbox, read-back, breaker, saga, human queue with context | `core/executor.py`, `core/orchestrator.py` | Safety controls → Break a system → "A system is down" appears in Approvals; tests/chaos |
| 7 | Serve people where they work | One intent API; rules-first intents; web chat and a Microsoft Teams bot on the same API | `core/intents.py`, `policies/intents.v6.yaml`, `policies/teams.v1.yaml`, `apps/api/routes/teams.py` | Chat; Teams preview; Bot Framework Emulator ([docs/TEAMS.md](docs/TEAMS.md)). Not yet connected to a real Teams tenant (see Known limitations) |
| 8 | Prove cost and impact | Per-call metering in ₹, p50/p95, bench | `core/router/`, `core/metrics.py`, `bench/` | Dashboard (click any figure); `make bench` |

| Guardrail | Enforced by |
|---|---|
| No agent completes a reserved decision | Kernel classification before RBAC; verb allow-list checked at load and at run |
| POSH / grievance / whistleblower: route only | Deterministic lexicon routes; the packet says what the platform did *not* do; words visible only to the routed role |
| DPDP purpose, retention, access | Purpose tags on every PII row; retention clocks from the exit event with statutory holds cited; DSR access bundle |
| What personal data reaches a model | PII proxy: undeclared and prohibited fields stripped, names → `«PERSON_1»`, PAN/bank → vault placeholders. **Personal data** page shows the exact outbound payload per call |
| Fair hiring | Scores are arithmetic in `icp@v2`; claims need a verbatim span; `hire.reject_candidate` is reserved; gate D flags proxies |
| Labour law as rules | Notice, gratuity (5-year rule, 15/26, ceiling), encashment, EPF, F&F timelines in packs with tests. The simulated model's gratuity prose is deliberately wrong; the rule's number is the one that acts |
| Kill switch | Four scopes as table rows; paused runs park with context; automatic breaker on escalation rate |

---

## The extensibility claim, checkable from git

```bash
git log --oneline -- core/                       # every kernel change, each with its reason
git show --stat ccac514                          # FairHire: workflows, skills, policies, connectors — no core/
git log --stat --format='%h %s' -- workflows/leave_encashment.v1.yaml workflows/probation_confirmation.v1.yaml
```

Two kernel additions were needed before FairHire (fan-out steps and system-of-record operations for people who are not employees). They were made as separate `core:` commits *before* the line, and building it also surfaced one kernel bug (a crashing skill could stall a run), fixed in its own commit. All three are recorded in [PROGRESS.md](PROGRESS.md): a differently-shaped line is supposed to find gaps. The line itself, and the two rehearsal lines after it (leave encashment, probation confirmation), land on extension points only. CI fails any PR labelled `service-line` that touches `core/` (`tools/ci/core_freeze.sh`).

**Round 2 did change `core/`.** Twelve modules landed mostly on extension points, but the org model and approval chains are things every module needs, so they went into the kernel as scoped `core:` commits, separate from module commits (`git log --oneline --grep='^core:' 83fe9cc..`):

| Commit | Change | Why it had to be in `core/` |
|---|---|---|
| `d0fe2e1` | Devil's Advocate gate A asks the model only behind a measured trigger | The model review cost more than it caught; the trigger lives in the kernel's review gate, declared in the skill manifest |
| `d40786f` | Org tables (entities, branches, departments, positions, placements) | Additive schema in the system of record for the multi-entity org; existing `people.attrs` untouched |
| `e5f18c5` | System of record places people in the org tree (`place()`, `rename()`) | One transaction, one lifecycle event per real change, idempotent, so imports and seeds can re-run |
| `2957170` | Org helpers (`manager_of`, `chain_up`, `department_of`, …) | Approvals, leave, payroll and performance all need the same answers; no new kernel behaviour |
| `9dc0a12` | A queue task addressed to one person can only be answered by that person | Named approvers are a governance check, so the human queue must enforce it, not the screen |
| `475114c` | `core/approvals.py` resolves approval chains; the queue enforces named approvers; the registry refuses a chains pack that drops a reserved role | Chains decide who may complete a reserved decision, which only the kernel may do |
| `39642dc` | Chains can take the department from a run input | Headcount requests have no employee subject |
| `b83cca8` | Circuit breaker's run window breaks timestamp ties by insertion order | Bug fix: runs created at the same timestamp were picked in arbitrary order, so the breaker's last-N-runs window was not deterministic |

Seven later `core:` commits:

| Commit | Change | Why it had to be in `core/` |
|---|---|---|
| `073f526` | Modules can register record readers for chat intents | Core only dispatches, links the screen and audits, so later modules need no core change to answer in chat |
| `dba6716` | Chat messages stay out of the policy log | The policy engine logged full message text, complaints included, beside the sender's ID |
| `2f5cd9f` | Nobody decides a reserved item about themselves; longer IDs | The human queue must enforce it on every screen; short random IDs could clash |
| `f17381e` | The model router leaves a busy provider alone for as long as it asks | All model calls go through the router; on Groq's free tier each rate-limited call froze the run for about 18 seconds |
| `757ddac` | A skill whose code imports anything beyond pure computation does not load | "Agents have no network access" was a convention; the loader now checks it. It reads the source; it is not a sandbox |
| `e6f51d1` | "Today" is the day in India, not in UTC | Bug fix: between midnight and 5:30 a.m. every rule that depends on the date used yesterday |
| `24d193e` | Chat can book leave again after it was cancelled, and never twice | Bug fix: chat kept the first receipt for ever. Cancelling is now checked before it answers "already booked" |

One commit broke the house rule against mixing `core/` with a module: `b027516` (chat answers balance questions while the AI helpdesk is paused) changed `core/intents.py` together with `workflows/leave_balance.v1.yaml` and its tests. Remaining kernel requests that modules worked around are in [docs/CORE_REQUESTS.md](docs/CORE_REQUESTS.md).

[docs/DEVGUIDE.md](docs/DEVGUIDE.md) walks through adding leave encashment from zero.

![FairHire ranking: deterministic, with quoted evidence and a gate-D flag](docs/img/talent-ranking.jpg)

---

## Repository layout

```
core/          Gatekeeper, the kernel. Frozen during service-line work.
workflows/     extension point 1 — declarative YAML
skills/        extension point 2 — manifest + handler (+ prompt, simulated responder)
connectors/    extension point 3 — SDK adapters; _spares/ pre-registered for the live test
policies/      extension point 4 — packs with tests; extension point 5 — reserved registry
mocks/         stand-ins for TBO's mock APIs, deliberately not idempotent, with chaos modes
apps/api       thin HTTP layer;  apps/web  the console (React + Vite)
tools/hrx      scaffold · validate · test;  tools/seed.py  synthetic data
tests/         policy · governance · workflows · chaos · property · contract · fault_corpus
bench/         make bench + the Devil's Advocate fault corpus runner
docs/          DEVGUIDE · GOVERNANCE · COST · DEMO_SCRIPT · TRY_IT (click-by-click script)
```

Design: [DESIGN.md](DESIGN.md) · plan: [PLAN.md](PLAN.md) · working rules: [CLAUDE.md](CLAUDE.md) · log: [PROGRESS.md](PROGRESS.md)

---

## What is simulated, said plainly

- **Model provider.** The default `sim` profile is a deterministic in-process stand-in per skill (`skills/*/simulated.py`), receiving the already-tokenised payload. Some behaviours are scripted to exercise defences (an invented patent claim, a college-tier phrase in a rationale, imprecise gratuity prose) and are documented in [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md). `openai_compatible` is a configuration change.
- **TBO mock APIs.** TBO's starter kit was not available; `mocks/tbo.py` implements the systems the brief names. Connectors talk to them through a transport, so swapping in TBO's mocks is an adapter change.
- **Statutory values** marked *illustrative* in packs (state notice floors, retention periods) are placeholders for counsel. Gratuity and the F&F timeline follow the cited Acts.
- **Volumes** in the projection are assumptions (`config/costs.yaml`).
- **Login** is a real sign-in (session cookie, one shared demo password for fictional accounts) with a demo-only "switch user" list behind the **Demo** button, not an IdP.

---

## Known limitations

- **Teams checks a shared secret, not a Bot Framework JWT.** `/api/teams/messages` accepts `SETU_TEAMS_SECRET` as a bearer token or `?key=`. Azure sends a Microsoft-signed JWT; validating it needs a connector that fetches Microsoft's signing keys, which belongs in `core/` and is filed in [docs/CORE_REQUESTS.md](docs/CORE_REQUESTS.md). Until then use the Teams preview or the Bot Framework Emulator ([docs/TEAMS.md](docs/TEAMS.md)).
- **The Teams bot answers but cannot send.** Replies go back in the HTTP response; posting to Teams' `serviceUrl` and proactive cards need an outbound connector that is not built. Cards are shown on the Teams preview screen only.
- **Declining a proposed candidate rejection closes that application.** Approvals no longer offers Reject on exit clearance cards (`policies/decision_options.v1.yaml`), but `hire.reject_candidate` still lacks a "keep in process" outcome.
- **Speak up and a proxy's own log.** The app keeps Speak up requests out of its access log. A reverse proxy in front of it keeps its own log, so a deployment must exclude `/api/grievance/submit` and `/status` there too.
- **The newer lines' samples are small** (one pay run, two expense claims). Pages with no workflow of their own (the feed, helpdesk tickets, dashboards, awards, journeys) make no governed run, so `make bench` has no figure for them.
- **Some pages write outside the kernel's executor.** Tickets, the feed, joiner answers, one-to-one notes, referrals, saved reports and story pins write their own tables and add a history entry. They send nothing to an outside system and no AI can write them. Pay, leave, expenses, exits, letters and succession go through the executor.
- **Labour Codes.** Gratuity for fixed-term staff follows the Code on Social Security 2020 (`settlement.in.v5.yaml`) and final dues the two-day limit in the Code on Wages s.17(2) (`state_rules.v2.yaml`). The Codes' wider meaning of wages is not modelled; counsel to confirm.
- **Pay is illustrative.** Tax and deductions follow packs marked illustrative, and no bank is connected.
- **Only the menus are in Hindi and Tamil.** The words inside pages are English.

---

## Licences

| Component | Licence |
|---|---|
| FastAPI, Pydantic, PyYAML, pytest, pip-licenses | MIT |
| Tesseract OCR and its English data: read pictures of bills on our own server | Apache-2.0 |
| onnxruntime (MIT), tokenizers (Apache-2.0), numpy (BSD-3-Clause): run the chat's local sentence model | MIT / Apache-2.0 / BSD |
| Uvicorn, Starlette, httpx | BSD-3-Clause |
| Hypothesis (tests only) | MPL-2.0 |
| React, React DOM, Vite, @vitejs/plugin-react | MIT |
| TypeScript | Apache-2.0 |
| lucide-react (icons) | ISC |
| Schibsted Grotesk, JetBrains Mono, Noto Sans Devanagari (Google Fonts) | SIL OFL 1.1 |
| **Models** | `BAAI/bge-small-en-v1.5` (MIT; ONNX export by Qdrant, Apache-2.0) is fetched at build time and runs on our own server, to recognise informal chat messages. No other model is included. The `sim` profile is our own code. Any model configured under `openai_compatible` must carry a commercial-use licence (Apache-2.0 / MIT class). |

`make licenses` audits every installed Python package and fails on non-commercial licences; CI runs it on every push.

## Licence

HR Autopilot's code is released under Apache-2.0.
