# Suite parity checklist

What a full HR suite offers, what HR Autopilot has today, and what to build on `feature/suite-parity`.
We match **capabilities**, with our own screens, wording, name and artwork. Nothing existing is removed.

Source: Darwinbox public product pages, read 2026-12-19. Of the interactive demos, Teams was
and onboarding were walked to the end, and performance, recruitment and eleven others in part. Where a part was not
seen, the row rests on the product pages. "Ours" is judged from our module list.

| Area | What the suite offers | Ours today | To build |
|---|---|---|---|
| Core HR | employee profiles, org management, no-code workflows, documents | People, org chart, import, approval chains, state rules, approvals by kind, several at once or from a sheet, stand-ins while away | home page with app launcher, global search, company calendar, document requests |
| Time and attendance | check-in, shifts, rosters, overtime, timesheets, regularisation | My time and Leave pages | shift change, rosters, timesheets |
| Payroll | pay runs, payslips, tax declarations, cost dashboard | pay run, payslips, pay history and parts, month-by-month sheet, tax choice (illustrative) | cost dashboard (loans, bonuses, arrears and tax proofs are built) |
| Travel and expense | trip requests, claims, policy checks, budgets | claims, receipts, limits, trips to several cities, hotel nights, fellow travellers, advances | reading bills, booking |
| Compensation | salary review, budget, modelling, pay equity, total rewards | yearly pay review with budget, moving budget between managers, place in the pay range before and after | variable pay, pay equity, total rewards |
| Performance | goals, reviews, feedback, calibration | yes, with one-to-ones | choosing who gives feedback (goal progress and handing work down are built) |
| Talent | skills, development plans, succession | career, skills with levels against the next role, learning suggestions, development goals, succession plans, talent grid placed by managers, never by AI; second (dotted-line) managers | nothing large |
| Recruitment | requisition, jobs, screening, offers, insights | yes, with referrals | hiring insights, referral bonus |
| Onboarding | digital offer, smart forms, document checks, welcome page, bulk | onboarding workflow, page for new joiners, bulk start | more documents (sections, HR's check, reminders and policy sign-off are built) |
| Journeys | templates of timed tasks for life events | nine templates in a gallery, tasks for the person, manager and HR, common questions, private journeys | files on a journey, writing your own |
| Engagement | company feed, groups, recognition, events | feed, polls, events, company news, thanks with a monthly limit | nothing large: groups, photos, points and awards are built |
| Employee voice | surveys, sentiment, dashboards, follow-up action | pulse, speak up, insights, "you said, we did", action plans with owner, date and status | owner and date on "you said, we did" posts |
| Helpdesk | assistant, tickets, categories, time targets, analytics | chat assistant, tickets with targets and scores | analytics beyond the two dashboard charts (attachments and tickets from chat are built) |
| Analytics | ready-made visuals, plain-language search, subscriptions | saved reports, drill-down, CSV, plain-language questions, stories in plain sentences with pins, own dashboards, shared or sent weekly or monthly | nothing large: the engagement index is built |
| Microsoft Teams | chat actions: leave, recognise a colleague, approvals | chat answers for pay, claims, tickets, journeys, time and thanks; waiting cards | booking by card; decisions stay in the web app on purpose |
| Studio / agents | build apps and agents without code | workflow blocks, rules editor | agents made without code (form builder, automations by clicking and the connected systems page are built) |
| Localisation | country rules, languages | state rules for leave, gratuity, PF and the settlement date; UAE; menus, page titles, Home and parts of Leave in Hindi and Tamil | the words inside the other pages |

**What we have extra, and keep:** reserved human decisions, the Devil's Advocate, the tamper-evident history, name masking
before any AI call, cost per process, notice-first sourcing, and statutory checks on rule changes.

**Last step:** an original helper bot that takes people to the right feature, respecting what their role may open.
Built as Pip. It matches against the page list in code and never asks a model.

## Also missing (strategist review, 19 December)
Policy acknowledgement, asset register, stand-in approver,
notifications, mandatory training records, compliance calendar. Done since: leave screen, HR letters, phone menu.

## Build order
0. Repair: settlement follows the state rules (`settlement@v3`, `exit@v3`); four new reserved decisions. **Done.**
1. Navigation by role with global search, then attendance and leave, expense and travel, payroll, compensation.
2. Helpdesk tickets, journeys, new-joiner portal, feed and recognition, Teams cards.
3. One-to-ones, development plans, succession, referrals, storyboards, form builder, language.
4. Helper bot, then no new features before the finale.

A module counts as built only with: one full action by two roles, a saved record and history entry, one rule-based
refusal, seeded data, and a test that fails if it breaks.

## Walked demos: what each flow has to do

Notes on behaviour, in our own words. Our screens, names and wording are original.

### Microsoft Teams (walked 19 December, all seven topics)
| Flow | What it does | Ours |
|---|---|---|
| Ask for leave | A plain sentence fills in type and dates; confirm or edit first; half day, message and attachment; the manager gets a card to approve or reject | Plain sentence and waiting cards exist. To build: confirm-or-edit step, half day, attachment |
| Correct attendance | Dates, then place, then reason; a summary with in and out times to confirm; break, overnight shift, message and attachment | Built on My time, not in chat. No breaks or attachments |
| Thank a colleague | Ongoing or nomination programme, a badge, a note, points from the giver's balance, an optional card | Built on Together: what for, a note, a monthly limit. Badges, points, nominations and gifts are on Awards |
| Raise a ticket | Title, description, category and sub-category, up to three files, links; ticket number and a link back | Built on Helpdesk: topic, target, replies, score. No files or sub-topics |
| Look someone up | Yourself or a colleague; a short card, a link to the full profile, then "did that help?" | Profiles exist. To build: the card, limited to what the asker may see |
| Holidays | Fixed and optional days; request an optional one with a note to the manager; status on each row | Built on Leave: fixed and optional days. An optional day is limited by rule, not asked for |
| Policies | A link to the policy library | Built: Company policies, with signing. To build: a link from chat |
| Suggestions | A menu of everything the assistant can do | Built as Pip |

**Where ours goes further:** approval opens HR Autopilot so the decision leaves a receipt, every answer names its rule,
and a ticket that reads like harassment or a grievance goes to the private route instead.

### Leave and attendance (walked in part on 19 December)
Seen: the first 7 of 27 employee leave steps and most of the 26 employee attendance steps.
**Not yet seen:** the manager parts (17 leave steps, 35 attendance steps).

| Flow | What it does | Ours |
|---|---|---|
| Leave balances | For each type: available, earned this year, carried over, used, yearly total; the policy behind it | Built on Leave |
| Ask for leave | Type, dates on a calendar that marks days off, half days, total working days before sending; for yourself or someone else | Built on Leave, for yourself only |
| Check in | Place and planned work; may be limited by network or location | Built on My time; no location is stored |
| Month view | Present, absent, unpaid and overtime totals; average hours; late arrivals; shift, weekly off and the policy that applies | Built on My time |
| Requests | Missed check-in, work outside the office, planned overtime, shift change; overnight shifts and breaks | Missed check-in is built; a manager decides. Planned overtime, shift change, timesheets and a team rota are on Shifts and hours |

### Travel and expense, payroll, pay review (walked in part on 19 December)
Seen: claiming for a trip and asking for one; payroll's employee start and the input checks; the first half of pay review.
| Flow | What it does | Ours |
|---|---|---|
| Claim | Link a trip, add expenses by hand or from a photo of a bill, set-rate day allowance, draft, send | Built, except reading the bill from a photo and drafts |
| Trip | Purpose, dates, class, hotel, fellow travellers, preferences, advance | Built: purpose, cities, dates, class, hotel nights, fellow travellers, estimate, advance. No preferences or booking |
| My pay | Salary parts, hide amounts, flexible parts, tax declaration, payslips | Built, except flexible parts and proofs |
| Pay run | Choose people, check inputs (joiners, attendance, earnings, deductions), verify, approve, release | Built: worked out, sent to Finance, signed, payslips, loans, bonuses and arrears |
| Pay review | Plans with dates and budgets, a guideline range, managers' budgets used and left, comparison with peers | Built: guideline, budget, two approvals. No variable pay, incentives or peer charts |

### Performance, recruitment and onboarding (walked on 20 December)
Seen: performance goals, the start of 360 feedback and calibration (not self review); recruitment as a recruiter (not as
recruitment head or candidate); onboarding as a new joiner and as an administrator, to the end.
| Flow | What it does | Ours |
|---|---|---|
| Goals | Weighted goals with progress, smaller activities under each, hand a goal down to the team with targets, team and company views | Weighted goals with checks. Built: progress, activities, handing down, team and department views |
| 360 feedback | HR opens a round; the employee names peers, reports and outsiders; the manager approves; reminders and status | Built: naming people, the manager agrees, status, AI draft summary. To build: people from outside, reminders |
| Calibration | A list of rounds, ratings changed in a table, a history for each person, publish to manager or employee | Built, with a guideline that is never enforced |
| Recruiter | Section menu, tasks, my interviews, openings, requisitions, candidates by stage with a match score, offer with template, preview and approval | Built, except a personal interview list and an offer preview |
| New joiner | Welcome page with progress and key people, a form in sections, company policies to sign, statutory forms, tasks | Welcome page and tasks. Sections, HR's check, reminders and policy sign-off are built |
| Onboarding desk | Start one or many, choose the templates, progress for each person, nudge whoever is late | Built: bulk start, progress, reminders. To build: choosing templates |
| Layout | A side panel under your own name, and a section menu for each area | Built, with our own look |

**Where ours goes further:** each figure names its rule, the AI is refused if it tries to approve or sign, and a signed pay
run carries a fingerprint that shows if any line changed afterwards.
