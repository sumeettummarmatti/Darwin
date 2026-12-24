# HR Autopilot — Progress Log

Running log. Newest session at the top. Update at the end of every working session: what shipped, what was decided, what was reversed, what is open.

**Rule:** no number enters this file unless it came out of `make bench`. Estimates are labelled as estimates.

---


## 2026-12-24 (evening): runs anywhere, and an easier README

- **One command to run:** `docker compose up -d --build`. `HIRA_DOMAIN` with `--profile https` adds automatic HTTPS through Caddy. The container now also follows `PORT`, for hosts that choose it. `.env` is kept out of the image.
- **README** is short, with pictures and steps. The technical detail moved to `docs/DETAILS.md`. `DEPLOY.md` is now for any server; our own server's notes moved to `docs/DEPLOY_OUR_SERVER.md`.
- **Checked from a fresh clone:** the Docker route, the no-Docker route, a custom `PORT`, HTTPS on localhost, back up and restore (same record counts after), and the README's five steps in a browser.
- **Not tried:** Render, Railway and Fly.io, and a real certificate for a real domain.
- `core/` was not changed.

## 24 December 2026: HiRa, and the submission

- **Fixed:** the chat booked leave on holidays and weekends and used up a day. The chat and the Teams form now read the same calendar as the leave page (`tests/workflows/test_chat_days_off.py`). Small core change: `core/intents.py` asks the leave module through the existing reader hook.

**Shipped (branch `feature/hira-logo`; goes live when the full check passes)**
- The product is now called **HiRa**, with a logo whose "i" is a person. Older notes and old workflow versions keep the earlier name.
- Core: a withdrawn hire never signs in, even if the directory was down when HR withdrew the offer. An undo that could not finish is recorded as partial, and the HR head sees **Try again** in New joiners.
- The sentence model loads when the server starts. Before, the first chat message after a restart took about 6 seconds.
- The website no longer asks for a separate user name and password before the app's own sign-in page.

**Found**
- The withdrawal fault was found by an outside review, then reproduced with a failing test before the fix.
- Full checks on 23 December ran without the sentence model, because its libraries were missing from a rebuilt test environment. Checks now set `SETU_MATCH_MODEL`.

**Open**
- `bench/results/latest.md` was measured with onboarding v3. Run `make bench` again before quoting new numbers.
- Which punch line to keep: the sign-in page says "HiRa does the paperwork. People make the decisions."; the film and slides say "Leave the paperwork. Keep the say."
- The competition asks teams to declare AI coding assistants. The README does not do this yet; the team must decide.

## 23 December: gaps found while preparing the full walkthrough
Found by opening every page as all 17 people and using each feature, not by reading code.
- **Resignations sent in chat were never tracked.** They started the exit but did not appear in Exit cases. Every exit run is now a case (`adopt_exits`).
- **Withdrawn offers.** The HR head can take back an accepted offer (`hire.withdraw_offer`, reserved v11). Onboarding is undone step by step and the account suspended.
- **Extra roles.** The HR head can give or take back a role on *Who can see what* (`access.grant_role`, grantable list in rbac v7). HR, finance, legal, privacy and ethics roles are not on the list.
- **Sign-in codes by real email**, off unless `SETU_SIGNIN_*` is set (`mocks/signin_mail.py`, Python's own SMTP client). This is the one exception to "mail is never really sent": every code goes to one fixed test inbox, and our records never hold it. At most five codes an hour per person (joiners v4).
- The history log names new hires; Automations is offered only to the HR head, who is the only one who can use it.
- **Core changed** (own commit): roles granted by the HR head are read at sign-in; undoing a run closes its open questions.
- **Salary loans.** Finance is asked about an open loan however the exit began, chat included (`exit.facts` reader).
- **Teams window finished** (`teams.v4`): Activity, channels, calendar and search read real records; the assistant tells people when their request is decided; expense and payslip cards; the conversation is kept, but never words that could be private.
- **Decided:** no real Microsoft tenant. The account would take too long to activate, so the simulation is what we show.

## 22 December: new hires sign in as themselves; Teams for everyone; anonymous choice; icons
- **Shipped and live:** a candidate hired through the rounds can sign in on their joining day with their own work email and password. The first sign-in uses a one-time code that the company directory emails itself (expires, works once, stored hashed). Passwords are stored hashed per account. Sign-in opens on the start date (`joiners.v3`, table `signin`), and five wrong tries lock it for an hour.
- **Fixed:** suspending an account in the directory only wrote a note; the account stayed active. It is now suspended, and an open session stops working at once.
- **Core change (own commit):** the kernel's user list is the seed users plus directory accounts whose sign-in has opened. If the directory is down, no new hire can sign in and staff carry on (found by the chaos test).
- **Reserved:** `access.grant_role` belongs to the HR head (`reserved_decisions.v10`). New hires start as employees only.
- **Teams view for all 17 demo staff**, managers included. Viewing as someone else stays HR-only.
- **Chat:** before a harassment or bullying complaint is sent, the person chooses with or without their name (`understanding.v2`). Fraud goes straight to the ethics officer.
- **Icons:** 21 apps use our own drawn icons, centred in their circles.
- **Open:** a withdrawn offer does not switch the account off automatically (no `hire.offer_withdrawn` event yet; HR suspends it). No screen yet for the HR head to grant a higher role. On the live site, the demo data has no hire with an offer waiting, so the first-sign-in path was checked there only up to the code request; the whole path is covered by `tests/workflows/test_hire_signin.py`.

## 21 December, after midnight: three date bugs the full check exposed
- **The demo data would not load from 22 December to 5 January.** Devil's Advocate called an earlier settlement out of date because the chat wording rules had a new version. `reserved_decisions.v9` lists the packs that only read wording; every other pack is still compared. `tests/workflows/test_dates.py` loads the data on six days around the finale.
- **Times in a workflow were read as UTC.** Email stopped at 5 in the morning after the last day instead of 23:30. They are now office time.
- **Some tests passed only on certain days.** Tests now run on a fixed day.

## 20 December, late night: bills from a picture
- **Merged** the `ocr` branch by Tanisha Jayabalan: a picture of a bill fills the expense form. It is read on our own server with Tesseract.
- **Corrected after review:** a tax rate was read as tax, a bill number as tax, and a subtotal as the total. Doubtful fields now stay empty.
- **Moved:** the optional AI reading went straight to the internet from the expenses code. It now goes through `core/router`, is metered and logged, and the button appears only when a model is configured. This is why `core/` changed.
- **Open:** tried on one clean invented bill. Crumpled or handwritten bills are not measured. No picture model is configured, so the AI reading is tested only against a stand-in.

## 20 December, late night: informal messages
- **Built:** a second look for informal English and Hinglish (`core/understanding.py`, `core/router/local_match.py`, `policies/understanding.v1.yaml`), and reading informal dates (`core/leave_text.py`, `policies/chat_words.v1.yaml`). `core/` changed with the user's approval: the chat entry point lives there.
- **Found and fixed:** a date the chat could not read was booked as tomorrow. Informal complaints reached the language model (22 of 24 in the test set).
- **Measured:** `docs/CHAT_UNDERSTANDING.md`. A small English model did better than two multilingual ones on Hinglish in English letters.
- **Reversed:** a rule that offered a resign button for "i wanna quit"; it did the same for "I don't want to resign". That message goes to HR.

## 20 December, night
- **Shipped and live:** the assistant inside a Teams window with nine working cards (`teams.v3`), one size for every control, and chat answers for the notice period and how to take leave, worked out by rule (`intents.v8`).
- **Found on the live site and fixed:** a question about resigning started a resignation, and a question about leave booked a day.
- **Open:** the bot in a real Teams account, waiting for the user's approval. Steps are in `docs/SUITE_HANDOFF.md`.

## 20 December 2026: suite, continued (branch `feature/suite-parity`, not on `main`)

**Shipped on the branch.** Payroll with loans, bonuses, tax proofs and signed runs. Exit v4. Shifts, overtime and swaps. 360 feedback,
talent review and awards. Forms, company policies to sign, engagement, dashboards (nine ready-made) and stories. Automations and
keys that let an outside system read totals. A page showing who can see what. Files on helpdesk tickets. A person's job on any past
day, worked out from the moves already recorded. Menus in Hindi and Tamil. A new frame: a dark band, large app tiles, and the demo
controls behind one button.

**Measured.** `make bench` now has a second table for the newer lines, on their own sample cases. Performance and recruitment show
unfinished runs because those wait for the employee or candidate. The samples are small and say so.

**Fixed in `core/`, with the owner's yes, each in its own commit.** "Today" was the UTC day, so date rules were a day behind until
5:30 a.m. in India (`e6f51d1`). Chat still said "already booked" after leave was cancelled (`24d193e`).

**Corrected after a review.** Gratuity ignored fixed-term staff, who qualify after one year since 21 November 2025; `settlement@v5` and
`exit@v5` fix it, and older runs still replay on v4. Final dues are now due in two days, not up to seven (`state_rules@v2`, Code on Wages s.17(2)). Open for counsel: a fixed-term resignation before the end date; the wider meaning of wages.

**Reversed.** The thanks report listed who was thanked; it now stops at group totals, so it cannot be used to judge people. A pay
report hides small groups and also drops the total beside them, which would have given the hidden figure away.

**Open.** Reports as of a past date, changes dated ahead, emails in the audit page, attendance and performance dashboards, bills read
from a photo, words inside pages in Hindi and Tamil. The branch is not merged and the live site runs the older version.

## 19 December 2026: suite expansion (branch `feature/suite-parity`, not on `main`)

**Shipped on the branch.** Everyday pages: My time, Leave, Expenses and trips, Pay, Letters, Helpdesk, Together (feed and
thanks), Journeys. People pages: New joiners with bulk start, One-to-ones with development goals, Pay review, Succession,
Referrals. Pip, a guide that finds pages without AI. Chat and Teams answer for the everyday pages. A Menu button on phones.
`core/` was not changed by any of these.

**Decided.** We match what a full HR suite does, never how another product looks. Pay figures and tax are illustrative and no
bank is connected. No AI suggests pay, ranks people or names successors. A private matter is kept off tickets, the feed and
shared meeting notes by the same wording rules the chat uses. A referral stores nothing about the friend until they apply.

**Reversed.** Chat used to check for "resign" before harassment wording, so "I was harassed and want to resign" started a
resignation. `intents@v5` checks the complaint first. A review also found that rule checks copied private facts (a private journey's
name, a successor's reason, raises, tax amounts) into the history log. They now stay out, and a test reads the whole log.

**Open.** Shift change and planned overtime, storyboards, a form builder, interface language. After cancelling leave on the
page, chat still calls the day booked (the check is in frozen `core/intents.py`). The new pages have no bench figures.

## Round 2 (from 2026-12-19): team of two

Plan: `HR_Autopilot_TEAM_PLAN.md` (shared outside the repo). Sumeet owns `core/`, shared files and platform features;
Shrujanna owns modules built as workflow + rules + skill + screen. Engine change requests go in `docs/CORE_REQUESTS.md`.

### Sumeet

- 2026-12-19 · M0 done: chat fixes committed (balance lookups survive a paused helpdesk; repeated leave requests say
  "already booked"). Module scaffolding: `apps/api/routes/` loads every module's router automatically; `apps/web/src/modules.ts`
  registers module pages and menu entries. `reserved_decisions.v5` adds the Round 2 reserved actions; `rbac.v2` adds
  admin_ops, hr_ops, dept_head, candidate; demo users USR-112 (Admin), USR-113 (HR Ops), USR-114 (Head of Engineering).
- 2026-12-19 · **Found while recording the walkthrough (fixed).** The welcome draft sent the buddy's and manager's real names
  to the model: the DPDP pack masked only the employee's own name. `dpdp@v2` classes `buddy_name` and `manager_name` as
  identifiers. Fair sourcing said "Not blocked" when the AI had been refused, because the page read the refusal from a queue
  item the recruiter may no longer see; it now reads the step. Test: `tests/contract/test_names_never_sent.py`.
- 2026-12-19 · **Found only by running the live site on Groq (fixed).** Reset and first start made their sample-data calls
  on Groq while holding the site's lock; past the free tier's 100 requests a day each call waited about 18 seconds, so the
  site froze for 15 minutes. Sample data now always loads on the simulator, and the router leaves a busy model alone for as
  long as it asks (10 s to 2 min), answering from the simulator meanwhile (core change, own commit). The feedback and
  interview summaries got an empty answer from gpt-oss-20b every time: asked for character offsets, it spent 2,046 of 2,048
  tokens counting. Prompt v2 asks for the quote only; code finds it and computes the span.
- 2026-12-19 · **Sign-in and roles.** A sign-in page replaces the "You are" dropdown. Demo accounts from `users.yaml`, one
  demo password (`SETU_DEMO_PASSWORD`, PBKDF2-hashed), HMAC-signed session cookie, stdlib only. Every `/api/*` route needs
  a session (401), a `user_id` that is not the session user is refused (403, session wins), and `rbac.v3` adds
  `page_roles`, `route_roles`, `home_page` and `full_access_roles`. Each role lands on its own home page; the menu shows
  only its pages; a hidden page says "Why can't I see this?" with the rule ID and pack version. "Demo: switch user" stays
  for judges (`SETU_DEMO_SWITCH=0` turns it off). Module routes use `Depends(current_user)` from `apps/api/auth.py`.
  Basic auth at the proxy stays in front. Test: `tests/contract/test_auth.py` calls every `/api/*` route signed out.
- 2026-12-19 · **Devil's Advocate gate A: model only behind a measured trigger** (core change, own commit). On Groq the
  v1 gate escalated 62% of exit runs, with 9% precision and no defect caught that the rules missed
  (`bench/results/groq.md`). Now every class a rule can decide is decided by rules alone. The model is asked only when
  the trigger declared in `skills/devils_advocate_review/manifest.yaml` fires (`trigger.unchecked_facts_at_least: 1`:
  the run carries facts no rule on the step reads and no person decided), and a model objection counts only if its
  evidence names one of those facts. No trigger declared = rules-only.
  Measured on the simulator (`make bench`): exit and onboarding automation unchanged (81% / 98%, 0% / 11% escalated);
  Devil's Advocate cost ₹0.0806 → ₹0.0062 (all of the ₹0.0062 is the fault corpus; the bench's normal runs never ask the model). The model is now asked on 2 of 20 corpus cases (the two
  judgement cases); previously on all 17 that reach gate A. Fault corpus before → after: rules 88% → 88%, rules + model 88% → 88%,
  judgement-only 0/2 → 0/2 (the simulator reviewer never objects), false alarms 0% → 0%. A new test with a noisy stand-in
  model (objects to everything) shows it cannot raise a false alarm on a clean step. Re-run on Groq the
  same day: exit escalations 62% → 0% (see "On Groq" below).

### Shrujanna

- (start here)

### Round 2 overnight build (2026-12-19)

**Shipped**, each with tests, a demo seed and a screen (files per module: README, "Round 2 modules")

- **Exit v2**: resignation and involuntary cases, clearance cards per team, F&F clock with reminders.
- **Performance and PIP**: goals, sourced feedback summary, ratings by people only, calibration, improvement plans that can hand over one involuntary exit.
- **Org, directory, importer**: multi-entity org tree, role-based field hiding with logged reveal, re-runnable import.
- **Recruitment and careers site**: requisition to offer, rule score with résumé quotes, interview booking, hand-off to onboarding.
- **Reports and workforce plan**: fixed catalogue, AI only picks a report and filters, small groups hidden, headcount requests.
- **Approval chains and state rules**: edited on screen, checked against the reserved registry and statutory limits before going live.
- **Speak up, pulse surveys, career paths**; **Teams bot** with a preview screen.
- **Approvals decision options** per reserved action (`policies/decision_options.v1.yaml`), so a clearance card can no longer be rejected into closing an exit.
- **Chat intents v4**: exit, tasks, review, pulse, jobs and Speak up answered from the modules' own records.
- **Access rules** (`policies/rbac.v5.yaml`): people see only the processes, queue items and records that are theirs.
- Menu grouped into Home, Lifecycle, Voice, Insights, Configure and Trust, folded sections remembered per person.

**Core changes since `83fe9cc`**: thirteen `core:` commits (`d0fe2e1`, `d40786f`, `e5f18c5`, `2957170`, `9dc0a12`, `475114c`, `39642dc`, `b83cca8`, `073f526`, `dba6716`, `2f5cd9f`, `f17381e`, `757ddac`), each with its reason in the README. `b027516` also changed `core/intents.py` in the same commit as a workflow, which breaks our own rule.

**Decided** (D21 to D24 below).

**Checked**: the 3-minute demo in `docs/TRY_IT.md` was driven through the API on a fresh seed, not clicked through in a browser.

**Open**

1. A "keep in process" outcome for a proposed candidate rejection.
2. Open rows in `docs/CORE_REQUESTS.md`: a step that starts another workflow, a blocked state on queue items, pinning the chain version at run start, compensation for fan-out steps, a job hook for module sweeps, and Teams token validation and outbound messages. The app now keeps Speak up requests out of its own access log; a proxy in front must do the same.
3. Resolved: the bench and fault corpus were re-run on Groq on 19 Dec.
4. Add the Round 2 modules to `make bench`; they have no measured cost or automation rate.
5. Resolved: the workforce plan figures now match the larger demo company, so most departments show a gap to fill.
6. `docs/evidence/` is still the Round 1 capture (96 tests).

---

## Status at a glance

| | |
|---|---|
| **Phase** | Build (Phases 1–5 compressed into one session on the user's instruction — see D13) |
| **Next gate** | Real model provider + TBO's mock contracts; then re-run `make bench` and the fault corpus |
| **Blocking unknowns** | Round deadlines · TBO volumes · TBO mock API contracts · real model provider for calibration |
| **Kernel decision** | Own durable state machine on SQLite (D14); workflow format unchanged |
| **Tests** | 270 test functions (`def test_`). Last full run on 2026-12-19 passed. Two earlier runs that day each hit one intermittent seeding error: `UNIQUE constraint failed: records.id` in `mocks/tbo.py` while `tools/seed_modules/recruitment.py` books meetings. It passes on re-run. Cause: two records could draw the same random ID. Fixed in `0aef6b6`: a taken ID draws another |

### Gate status

| Gate | What it proves | State |
|---|---|---|
| 0 | Round 1 submitted, no unprovable claims | 🟨 `docs/ARCHITECTURE_6PAGE.md` drafted from built and measured work; video not recorded (beat sheet in docs/DEMO_SCRIPT.md); not submitted |
| 1 | Vertical slice: one step through all 7 governed-flow steps | ✅ every connector step: Devil's Advocate → authorize → outbox → connector → read-back → audit → ₹ |
| 2 | Onboarding end to end, real ₹/run and automation rate | ✅ on the simulated provider (rates are a declared card, see COST.md) |
| 3 | Reserved-decision drill clean | ✅ `/api/drill`, `tests/test_governance.py` |
| 4 | **Exit line added with zero `core/` commits** | ✅ exit commit touches no `core/` file; FairHire needed two kernel additions first (D17) |
| 5 | Every published number reproducible by `make bench`; 3 unseen requirements rehearsed | 🟨 bench ✅; two rehearsals of three (leave encashment, probation confirmation) |

### Measurements

From `make bench`, sim profile, synthetic dataset (bench/results/latest.md). Rupees use the declared rate card.

| Workflow | ₹/run p50 | ₹/run p95 | Automation rate | Cycle time p50 | Escalation rate | Measured on |
|---|---|---|---|---|---|---|
| Onboarding | ₹0.0046 | ₹0.0201 | 98% | demo clock (not meaningful) | 11% | 9 runs |
| Exit | ₹0.0049 | ₹0.0057 | 69% | demo clock | 0% | 8 runs |
| Leave | ₹0.0000 | ₹0.0000 | 92% | demo clock | 0% | 40 runs |
| Helpdesk | ₹0.0028 | ₹0.0278 | 100% | demo clock | 0% | 16 runs |

**On Groq** (`python -m bench.run --profile groq`, 2026-12-19; bench/results/groq.md): 50 real model calls (44 on gpt-oss-20b, 6 on gpt-oss-120b), provider-reported tokens, Groq list prices at ₹88/$, no simulator fallbacks.

| Workflow | ₹/run p50 | ₹/run p95 | Automation rate | Escalation rate | Measured on |
|---|---|---|---|---|---|
| Onboarding | ₹0.0397 | ₹0.0667 | 98% | 11% | 9 runs |
| Exit | ₹0.0141 | ₹0.0202 | 69% | 0% | 8 runs |
| Leave | ₹0.0000 | ₹0.0000 | 92% | 0% | 40 runs |
| Helpdesk | ₹0.0090 | ₹0.0317 | 100% | 0% | 16 runs |
| Sourcing | ₹0.2440 | ₹0.2440 | 91% | 0% | 1 run |

Exit fell from 81% when exit v2 added three department clearances that people sign off (IT, Admin, HR Ops); no exit was sent to a person because the AI was unsure. The harness now also sends the person an approval chain names; before, its stand-in approver was refused.

**The earlier negative result, and what fixed it:** on 20 Nov the Devil's Advocate's model layer raised 32 objections on Groq with 9% precision, escalated 62% of exits and took 57% of run spend, adding no catch over the rules. After the measured trigger (`d0fe2e1`) it raised 0 model objections on Groq, escalated 0% of exits, false-alarmed on 0% of clean steps and cost ₹0 in normal runs, because none of them fired the trigger (its ₹0.0249 is two calls on planted cases). Catch rate is unchanged at 88%: the model layer still adds nothing.

| Devil's Advocate | Value | Measured on |
|---|---|---|
| Objections per run (bench week) | 22 over 86 runs, mostly low-severity compensation advisories | bench |
| Objection precision (upheld by human) | 4 of 4 resolved (resolutions are mostly kernel read-back verifications) | bench |
| Catch rate on fault corpus | 88% (rules); 88% (rules + model) | 16 planted, sim |
| False-alarm rate on clean steps | 0% | 4 clean |
| Cost overhead | ₹0 in normal runs; the model is asked only on planted cases (cap: 8% of run budget) | bench, sim |

## Decisions

Append-only. If a decision is reversed, add a new row rather than editing the old one — the reversal is the useful information.

| # | Date | Decision | Reason | Reversed? |
|---|---|---|---|---|
| D1 | 2026-11-18 | Depth line is **onboarding**; **exit** is the second line | TBO's mock APIs are an onboarding toolkit; exit is the mirror image and carries the richest governance surface | — |
| D2 | 2026-11-18 | **Kernel-first, demo-second** | Governance + extensibility = 40%; bolting them on afterwards is visible to judges | — |
| D3 | 2026-11-18 | Agents have **no network egress**; the kernel is the only path out | Makes the non-negotiable guardrails structurally enforceable rather than aspirational | — |
| D4 | 2026-11-18 | Devil's Advocate as a kernel component at gates A/B/C | The real risk in agentic HR is a *confidently wrong* plan, which confidence thresholds do not catch | — |
| D5 | 2026-11-18 | Devil's Advocate capped at 8% of workflow budget; deterministic pre-filter runs first | An unbounded critic is a cost disaster, and judges will probe exactly that | — |
| D6 | 2026-11-19 | **Talent intelligence (FairHire) is the extensibility proof, not a fourth depth line** | Brief penalises shallow coverage; a differently-shaped line is a stronger test of the extension model than exit (which is onboarding backwards) | — |
| D7 | 2026-11-19 | **No live sourcing or mail vendor.** `sourcing_mock` + `mail_mock`, synthetic profiles only | Competition rule: synthetic dataset and mock APIs only, no real personal data in any tool or model | — |
| D8 | 2026-11-19 | Sourced people with no lawful basis are **`pointer_only`** — no profile, no score, no model call | DPDP offers only consent or narrow legitimate uses; no GDPR-style legitimate-interests basis exists for non-applicants | — |
| D9 | 2026-11-19 | No-raid guard checks **TBO's** non-solicit obligations, not the candidate's freedom to move | Post-employment non-competes are void under s.27 Indian Contract Act; non-solicit clauses binding TBO are enforceable | — |
| D10 | 2026-11-19 | ICP scoring is **deterministic**; the model only returns claims with character spans | Satisfies the cost rule, the explainability guardrail and invented-qualification defence with one mechanism | — |
| D11 | 2026-11-19 | `core/` freeze CI check and the cost meter both land in **week 1**, not later | "Zero core commits" is unverifiable after the fact; a late cost meter produces estimates dressed as measurements | — |
| D12 | 2026-11-19 | Phase 0 is **documents and video only** — no production code until Gate 0 | Round 1 is shortlisted on design, governance and cost logic. Writing kernel code now optimises for a round we have not reached | Reversed by D13 |
| D13 | 2026-11-19 | Build the platform now, overnight, kernel-first | Explicit instruction from the team lead to build and push through the night. Reverses D12 | — |
| D14 | 2026-11-19 | Own durable state machine on SQLite instead of Temporal | Zero-setup `make up` for judges; state in the same DB as the record; every step persisted before and after acting so a killed process resumes (tested). Schema is plain SQL that ports to Postgres | — |
| D15 | 2026-11-19 | Default model provider is an in-process **simulated** profile with a declared rate card | No real data may reach any model; reproducible bench; provider swap stays a config change (`openai_compatible` profile exists). All rupee figures are labelled as rate-card based | — |
| D16 | 2026-11-19 | Our own record is written through the same governed executor (`hr.record` connector) | No back door: idempotency, read-back and audit apply to our writes too | — |
| D17 | 2026-11-19 | Kernel additions before FairHire: fan-out (`foreach`) steps, read-only actions, nested PII scrubbing, gate-D and suppression hooks for skills, SoR operations for sourced people | A differently-shaped line found real gaps. Made as separate `core:` commits before the line so the line itself touches no `core/` file | — |
| D18 | 2026-11-19 | Devil's Advocate model residue runs once per run, not before every irreversible step | Measured 46% of run spend with no catches on the sim provider; now 21%. Deterministic checks still run on every irreversible step | — |
| D19 | 2026-11-19 | Deterministic vault tokens (keyed HMAC of field + value) | Lets the kernel link a new hire to a prior contractor record (duplicate laptop) without anything outside the vault seeing the PAN | — |
| D20 | 2026-11-19 | Asset linkage uses a dedicated identity-key token, not the PAN token | Passing the PAN token to the asset system would itself breach purpose limitation | — |
| D21 | 2026-12-19 | The reserved registry is the **minimum** for approval chains: a chain may add approvers and name people, never remove a required role | Chains are edited on screen by HR; the safeguard must not be editable there. Checked when the pack loads | — |
| D22 | 2026-12-19 | Small-group threshold **k_min = 5** for Speak up, pulse surveys and reports, held in each policy pack | Below five, a number can point at one person | — |
| D23 | 2026-12-19 | **Nothing can be decided from Teams**; cards link to the console | A decision needs the full context packet and a receipt bound to what the person saw | — |
| D24 | 2026-12-19 | A career move needs the reporting manager, **then** the HR business partner (chain `career_default`) | The registry asks for the manager only; the chain adds HR | — |

---

## Open questions

Owner `TBO` means we proceed on a stated assumption and swap in the real answer when it arrives.

| # | Question | Owner | Working assumption |
|---|---|---|---|
| Q1 | Round 1 deadline, team size, submission portal | TBO | Unknown — **highest priority to resolve**; the whole plan is relative until this lands |
| Q2 | Headcount, monthly hires, exits, leave and helpdesk volumes | TBO | Public estimate: ~2,500 employees, Gurgaon HQ, ~72% of headcount in South Asia. Labelled as our assumption on the slide |
| Q3 | Mock API contracts: schemas, auth, rate limits, idempotency support on their side | TBO | Connector SDK absorbs differences; contract tests from day one |
| Q4 | Which policies are in the sample pack; jurisdictions beyond India | TBO | India only for statutory rules in the demo |
| Q5 | Live extension test time box | TBO | Rehearsing to < 25 minutes |
| Q6 | IdP — demo login or real SSO expected? | TBO | Demo login; SSO documented as a connector, not built |
| Q7 | Self-hosting available during judging, or hosted endpoints expected? | TBO | Hosted OpenAI-compatible endpoints; self-hosting costed at real GPU-hour prices if used |
| Q8 | Is the sourcing line wanted at all? Legal's position on first contact with non-applicants under DPDP | TBO | Build the governance mechanisms; present the lawful-basis question as open, not solved |
| Q9 | IP and participation terms | TBO | Marked "to be confirmed before launch" in the brief |
| Q10 | Temporal vs own Postgres state machine | Us | Decide in the week-1 spike, hard date, no extension |

---

## Risks being actively watched

Only the ones that could change what we do this week. Full list in `DESIGN.md` §20.

| Risk | Current read | Trigger to act |
|---|---|---|
| Round 1 deadline closer than we think | **Unquantified — Q1 is blocking** | Resolve Q1 before anything else |
| Gate 1 slips | Not started | > 3 days late ⇒ cut FairHire, protect Gates 4 and 5 |
| Gate 4 fails (exit needs core changes) | Not started | Stop feature work, fix the kernel |
| Devil's Advocate adds little over the deterministic pre-filter | Unmeasured | < 20% improvement on fault corpus ⇒ shrink it, say so on the slide |
| Over-engineering the kernel, under-building the demo | Live concern given D2 | Experience is still 10%; `DESIGN.md` §16 drop order is pre-agreed |

---

## Session log

### 2026-12-20, second session: the last tours, and what came from them

**Shipped** Automations for one department, office or grade, with a trial run. Travel overview, shared meals, travel preferences. Shift planning by managers, and a day off for working on a
day off. Survey groups, pay run checklist, attendance and performance dashboards, emails in the history log. Phone layout: wide tables scroll in their own box. 553 tests.

**Corrected** Final dues are two days everywhere, the company default included. A count of comments was shown in rupees on one approval.

**Left out on purpose** Surveys aimed by gender, naming who did not answer, approving many requests with one click, a manager booking leave for somebody else.

**Open** Bills read from a photo (no vision model), cost-centre splits, changes dated ahead, flexible pay parts, and inner page words in Hindi and Tamil.

### 2026-12-20 — Suite expansion: interviews, approvals, loan at exit, second managers (branch `feature/suite-parity`)

**Shipped** — interviewers' own list and an offer preview; leave rules in plain words; approvals grouped by kind, several at once or from
a sheet, and a stand-in while away; a loan still owed taken back at exit; second managers. `core/` is unchanged.

**Decided** — only leave and attendance can be decided several at a time, one receipt each. A stand-in must hold the role and decides in
their own name. A loan comes out of the leave payout only, at most half of it, never gratuity. A second manager approves nothing.

**Fixed** — interviewers could read each other's feedback before writing their own; a career test sometimes picked another person's task.

**Open** — counsel to confirm the loan limit; HR to confirm the 30-day stand-in limit. Today's date is in UTC, so before 5:30 am in India
it is still yesterday.

### 2026-12-20 — Suite expansion: feedback, joiner form, dashboards, automations (branch `feature/suite-parity`)

**Shipped** — naming who gives feedback; a private joiner form HR checks; own dashboards, shared or sent regularly; automations made
by clicking; a page of connected systems; feed groups and photos; company policies with signing. `core/` is unchanged.

**Decided** — a shared dashboard is worked out with the reader's own access. An automation is written as an ordinary workflow and passes
the same checks. Complaints, ratings and confidential opinions cannot start one. Timed work runs in `apps/api/background.py`.

**Fixed** — HR staff could not act on their own record; a manager's feedback task was hidden until the self review came in; goal ids
gave away the review process behind them.

**Open** — a failed connector step always goes to the HR business partner: the kernel fixes that, so an automation cannot choose who is told.

### 2026-12-20 — Suite build on `feature/suite-parity` (not merged, not live)

- **Shipped:** slim sidebar, top bar, home, all apps and a side panel for each area; org chart; talent review; stories; awards; shifts and hours; form builder; bonuses, arrears and loans (`payroll.v2`); tax proofs (`tax_proofs.v1`); goal progress (`goals.v1`). `core/` unchanged. What is left is in `docs/SUITE_HANDOFF.md`.
- **Found by a test:** "my manager keeps harassing me" was not routed as private; `intents.v6` fixes it.
- **Open:** the proof cut-off in January is illustrative; Finance to confirm.

### 2026-12-19 — Approval chains and state rules (Round 2)

- **Shipped:** `approval_chains.v1` (who approves, by department / entity / office / state / grade / amount; the reserved registry stays the minimum, enforced at load), named approvers enforced by `HumanQueue.decide`, nobody approves their own request; `state_rules.v1` (leave, PF, gratuity, F&F per state + UAE, statutory limits as guards); exit v2 F&F target and leave v2 read the state; two HR screens with check → make live.
- **Decided:** a state rule applies by the version in force on the last working day, and versions start today or later, so a running F&F clock is pinned while cases still serving notice pick up a change. Chains are pinned in the approval packet when the step is reached.
- **Open:** `/api/queue` `can_decide` is role-only and a chain is pinned at the step, not at run start (both in CORE_REQUESTS); state limits are synthetic, counsel to confirm. Seen on main before this work: `test_chat_intents::test_greeting…` expects an empty queue, but module seeds create items.

### 2026-11-20 (late) — Recorded evidence of every feature

- `docs/evidence/record_demo.mjs` drives the real console in Chrome and records one video per scenario (10 scenarios, 46 on-screen checks, all passing on Groq; FairHire on the simulator). `docs/EVIDENCE.md` maps every objective, guardrail and edge case to its video and tests; logs of the 96 tests, `hrx validate`, `hrx test` and `make bench` are in `docs/evidence/`.
- **Found by recording:** "Book 9 days of earned leave from …" (a chat suggestion) was not recognised as a leave request — `intents@v3` adds an action-word + "leave" rule with tests. A refusal title showed a code exception name and a breaker label read "It assets"; both now plain.

### 2026-11-20 — Plain-language console, real-model fixes, system-down notices

**Shipped**
- **Console rewritten in plain words.** Pages renamed (Start here, Dashboard, Processes, Approvals, Chat, Hiring, Safety controls, Rules, Privacy, History log). Technical detail (full figures, rule files, connector responses, history) is folded behind "Show details"; approval cards show the key figures only. Router reasons, step titles, concern types and roles are translated for people; the raw values stay in the audit log.
- **System-down notices (objective 6).** When a system is down (breaker open, or 3 failed attempts, or the checker cannot read it), the step now raises a `system_down` item in Approvals with context (system, step, attempts, last error, idempotency key) while the intent stays in the outbox. It is raised once per outage, closes itself when the step completes, and offers "keep waiting" or "undo". Two chaos tests.
- **Chat answers from the record**: greetings, "what is my name", "when is my laptop issued" (joining status). New `intents.v2` pack with tests; previously these fell through to policy retrieval and escalated with one canned sentence.
- **Privacy page shows where each model call was hosted** again ("Groq cloud (US)" / "built-in simulator").
- Dashboard shows cycle time ("Usual time to finish") on the main table.
- `docs/TRY_IT.md`: a click-by-click script of every scenario, with what each screen means.

**Found only by running on Groq (fixed)**
- **Hiring scored every applicant as missing must-haves**: the icp pack expected region codes (`IN-KA`) and the real model returns places as written ("Bengaluru."). The simulator had hidden this by returning codes. Fix: `icp@v3` adds a `place_codes` table and a `location_code` derive (rules, with tests); the skill only lower-cases and trims punctuation. Prompt v3 (`sourcing.extract_claims`) also removes the example number that tripped the C-PROMPT-RULE lint — **`hrx validate` had been red since prompt v2**.
- **Chat crashed in current Chrome** (an effect returned `scrollIntoView`'s Promise as its cleanup).

**Reversed / honest notes**
- **`core/` was changed in this session** — against the service-line freeze: plain-language strings in `orchestrator.py`, `devils_advocate.py`, `intents.py`; the system-down notice (`orchestrator.py`); the three record-backed chat handlers (`intents.py`). The first two are kernel behaviour and belong in core; **the chat handlers should move to an extension point** (open item).
- With real Groq the "invented claim" and "proxy-bias phrase" beats do not appear in Hiring — they are scripted into the simulator. Demo them on the simulator profile and say so.

**Open**
1. Move record-backed chat answers out of `core/intents.py` into an extension point (intent handlers as skills).
2. Console login with per-person roles (today: persona switcher behind Caddy basic auth).
3. HTTP transport for connectors (today in-process to the mocks; `/mocks/{system}/{op}` already exists).
4. ~~Workflow editing from the console~~ — done 20 Nov: Workflows page (blocks view, edit, check, make live as a new version).
5. DPDP correction requests have a kernel method (`core/dpdp.py`) but no API or screen.
6. Re-run `make bench` and the fault corpus on Groq; publish real-model ₹.
7. Chat phrasing gaps (e.g. "booking earned leave" is not recognised as a leave request).

### 2026-11-19 (morning) — Docker verified, Groq live, hearings

- `docker build` succeeds and the container serves, seeds and runs governed flows (the night's failure was a stalled Docker Hub pull).
- Groq profile (gpt-oss-20b → gpt-oss-120b, Apache-2.0); the key is asked for on the website, validated with Groq, kept in the git-ignored `.env`. Rejected key ⇒ banner asking for a new one, platform continues on the simulator.
- **Found only by running a real provider**: rate limits (429), JSON-mode validation failures (400), a schema miss in claim extraction (prompt v2 fixes it), and a race where the worker and an API call advanced the same run so every model call ran twice. All fixed, each in its own commit with a test.
- Live on Groq: Meera's faint ID escalated 20b → 120b on the measured trigger and stopped for a human; the exit packet, welcome draft, helpdesk (ONB-C1) and Devil's Advocate's reviewer all ran once each. Devil's Advocate's model reviewer raised a real objection of its own on the first live run. **Re-run the fault corpus on Groq** to measure what it adds (open item 1).
- Console: Devil's Advocate objections read as hearings (charge, evidence, defence, verdict); raw JSON replaced by readable fields everywhere.


### 2026-11-19 (night) — the platform, built

**Shipped** (all pushed to `main`, scoped commits, `core/` changes separate from service lines)
- Kernel (Gatekeeper): safe policy language and packs that refuse to load untested; reserved registry with load-time and run-time enforcement; hash-linked audit; PII proxy and deterministic vault; model router with measured escalation and per-call ₹ metering; governed executor (outbox, same-key retries, read-back verification, breaker); human queue with context packets and hash-bound receipts; durable orchestrator (scheduled steps, fan-out, saga, kill-switch parking, workflow circuit breaker); Devil's Advocate gates A–D; DPDP retention, DSR, consent, suppression; intent API; metrics with drill-downs.
- Service lines on extension points: onboarding, exit, leave, helpdesk, FairHire (sourcing, reply, assess-probe), and two cold rehearsals with hrx — leave encashment and probation confirmation.
- Console (React + Vite): overview, demo story, workflows with the run rail, decisions and receipts, chat, talent, guardrails, policy packs with gate-B review, personal-data payload viewer, audit chain.
- `hrx` scaffold / validate / test; `make bench` + fault corpus; 78 tests; Makefile, Dockerfile, CI with core-freeze and licence audit; README, DEVGUIDE, GOVERNANCE, COST, DEMO_SCRIPT.

**Found and fixed along the way** (each in its own commit)
- Bad facts crashed evaluation instead of failing closed; audit hash broke on SQLite int→REAL round trip; names scrubbed before emails left the domain visible; Devil's Advocate crashed when it could not read to verify (now waits); a crashing skill stalled its run (now routes to a human); a band exception approved without a band broke payroll templating (found by the bench).

**Honest results** — Devil's Advocate's model layer adds nothing on the sim provider; overhead 21% of (very small) run cost. Helpdesk is 25% tier 0 by nature. Cycle times are demo-clock artefacts.

**Open**
1. Run the bench and fault corpus against a real tier-1 model (`openai_compatible`), then decide on Devil's Advocate's model layer (PLAN §10 trigger: < 20% added ⇒ shrink).
2. One more cold rehearsal of the live extension test (leave encashment and probation confirmation done; probation's first rule had a window bug that its workflow test caught).
3. Round 1: review and submit `docs/ARCHITECTURE_6PAGE.md` (check it prints to six pages); record the video from `docs/DEMO_SCRIPT.md`.
6. ~~Dockerfile unverified~~ — verified 2026-11-19: `docker build -t setu .` succeeds; the container serves the console on :8000, seeds on first start, runs onboarding and the reserved drill.
7. The console has no authentication (demo "acting as" switcher); policy activation and reserved-list editing are therefore open to anyone who can reach :8000. Fine for a local demo, not for a shared deployment.
4. Threshold calibration curve needs a real model — not claimed.
5. Slack/Teams adapters: the chat surface uses the intent API, but no Bolt adapter is wired (no real workspace allowed).


### 2026-11-19 — Talent intelligence added; planning docs written

**Shipped**
- `DESIGN.md` §4.3 — master story: one week at TBO covering every feature, with a beat-to-section coverage map. Source for the video and finale run sheet.
- `DESIGN.md` §9.5 — FairHire: ICP scoring, lawful-basis gate, `pointer_only`, no-raid guard, governed outreach, effort table, drop rule.
- Cross-references updated: §2 service-line table, §3 scope, §16.11, §21 traceability, §22 asks, §24 sources.
- `PLAN.md` — phase plan with six gates, ownership map, critical path, pre-agreed change triggers.
- `CLAUDE.md` — ten invariants, extension-point rules, FairHire-specific rules, PR checklist.
- `PROGRESS.md` — this file.

**Decided** — D6 through D12.

**Devil's-advocate findings that changed the design**
1. The live-data version of sourcing is forbidden outright by the data rule. Reframed to mock connectors; stated on the slide rather than letting a judge find it.
2. DPDP has no legitimate-interests basis, so the standard European sourcing design has no lawful basis in India. This would have read as *disqualifying* to a governance-weighted panel. Inverted into the `pointer_only` gate, which turns the biggest liability into the most distinctive governance feature.
3. "Poaching" risk sits on TBO's side, not the candidate's — non-competes are void, non-solicit clauses binding TBO are not. The guard was redesigned to check TBO's obligations and surface the clause ID.
4. A third depth line would cost the depth mark the brief explicitly rewards. Reframed FairHire as the extension-model test case.
5. My own §19 week plan opened with kernel code while the actual next deliverable is the Round 1 document and video. Corrected in `PLAN.md` as Phase 0 with Gate 0.

**Open** — Q1 is blocking. Everything in `PLAN.md` is relative until the Round 1 deadline is known.

**Next session**
1. Resolve Q1 (deadline, team size, portal).
2. Draft `docs/ARCHITECTURE_6PAGE.md` against the §19 page map.
3. Draft `docs/DEMO_SCRIPT.md` video beat sheet from §4.3.
4. One architecture diagram good enough to be the only diagram.

---

### 2026-11-18 — Problem statement decoded; design doc written

**Shipped**
- Decoded all 7 pages of the TBO brief (`Building_Software_Faster.pdf`, mangled font encoding) into the compressed brief at `DESIGN.md` §1: eight objectives, non-negotiable guardrails, cost and model rule, three rounds, evaluation weights, rules.
- `DESIGN.md` v0.1 — 24 sections: service-line choice, two walkthroughs, four-plane architecture, governed action flow, governance kernel, compliance mapping, extension model, Devil's Advocate, cost and routing, safe failure, data model, surfaces, dashboard, creative add-ons, stack, repo layout, round plan, risks, traceability matrix, asks of TBO.

**Decided** — D1 through D5.

**Key reading of the brief** — governance + extensibility (40%) equals automation + cost combined, and the brief states outright that a clever demo an HR team could not safely run, or TBO developers could not extend, will not win. Hence kernel-first.

**Open** — Q1 through Q7, Q9, Q10.

### exit_v2 (Round 2 module)

- Exit v2 shipped: `workflows/exit.v2.yaml` (new runs; v1 runs finish on v1), `policies/exit_clearance.v1.yaml`, clearance task
  cards, F&F clock with keyed reminders/escalations, dashboard + CSV, seed of nine cases, handoff from PIP outcome "exit".
- Open question: `settlement.in.v2` ST-009 puts the statutory F&F due date at last day + 2; TBO's internal target in
  `exit_clearance.v1` is 3 days as TBO asked. Confirm with TBO / counsel which one the dashboard should hold people to.
- Open: Approvals still shows Reject on clearance cards; rejecting there closes the run (see CORE_REQUESTS.md).
