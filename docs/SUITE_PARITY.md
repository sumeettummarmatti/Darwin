# Suite parity checklist

What a full HR suite offers, what HR Autopilot has today, and what to build on `feature/suite-parity`.
We match **capabilities**, with our own screens, wording, name and artwork. Nothing existing is removed.

Source: Darwinbox public product pages, read 2026-12-19. Their 17 interactive demos sit behind a form and have **not**
been walked yet, so screen-level behaviour below is unverified. "Ours" is judged from our module list.

| Area | What the suite offers | Ours today | To build |
|---|---|---|---|
| Core HR | employee profiles, org management, no-code workflows, documents | People, org chart, import, approval chains, state rules | home page with app launcher, global search, company calendar, document requests |
| Time and attendance | check-in, shifts, rosters, overtime, timesheets, regularisation | leave only | **new module** |
| Payroll | pay runs, payslips, tax declarations, cost dashboard | gratuity and leave encashment at exit; payroll record at joining | **new module** (illustrative figures, synthetic data) |
| Travel and expense | trip requests, claims, policy checks, budgets | approval chain and reserved decision only, no claims screen yet | **new module** |
| Compensation | salary review, budget, modelling, pay equity, total rewards | none | **new module** |
| Performance | goals, reviews, feedback, calibration | yes | continuous feedback, one-to-ones |
| Talent | skills, development plans, succession | career, skills, learning suggestions | development plans, succession |
| Recruitment | requisition, jobs, screening, offers, insights | yes | referrals, hiring insights |
| Onboarding | digital offer, smart forms, document checks, welcome page, bulk | onboarding workflow | new-joiner portal, bulk start |
| Journeys | templates of timed tasks for life events | none | **new module** |
| Engagement | company feed, groups, recognition, events | none | **new module** |
| Employee voice | surveys, sentiment, dashboards, follow-up action | pulse, speak up, insights, "you said, we did" | owner, due date and status on actions |
| Helpdesk | assistant, tickets, categories, time targets, analytics | chat assistant | tickets and analytics |
| Analytics | ready-made visuals, plain-language search, subscriptions | saved reports, drill-down, CSV, plain-language questions | storyboards, scheduled reports |
| Microsoft Teams | chat actions: leave, recognise a colleague, approvals | chat and waiting cards | guided cards for each new module |
| Studio / agents | build apps and agents without code | workflow blocks, rules editor | form builder |
| Localisation | country rules, languages | state rules for leave, gratuity, PF and the settlement date; UAE | interface language choice |

**What we have extra, and keep:** reserved human decisions, the Devil's Advocate, the tamper-evident history, name masking
before any AI call, cost per process, notice-first sourcing, and statutory checks on rule changes.

**Last step:** an original helper bot that takes people to the right feature, respecting what their role may open.
It matches against the page list in code first and asks a model only when that fails.

## Also missing (strategist review, 19 December)
Leave screen with team calendar and holidays, HR letters, policy acknowledgement, asset register, stand-in approver,
notifications, mandatory training records, compliance calendar, phone layout.

## Build order
0. Repair: settlement follows the state rules (`settlement@v3`, `exit@v3`); four new reserved decisions. **Done.**
1. Navigation by role with global search, then attendance and leave, expense and travel, payroll, compensation.
2. Helpdesk tickets, journeys, new-joiner portal, feed and recognition, Teams cards.
3. One-to-ones, development plans, succession, referrals, storyboards, form builder, language.
4. Helper bot, then no new features before the finale.

A module counts as built only with: one full action by two roles, a saved record and history entry, one rule-based
refusal, seeded data, and a test that fails if it breaks.
