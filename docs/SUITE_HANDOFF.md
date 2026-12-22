# Handoff: suite build (read this first when you switch account)

**Updated:** 19 December 2026. **Branch:** `feature/suite-parity`. `main` is the stable version that is live; leave it alone.
To continue, tell the new session: "Read CLAUDE.md, docs/SUITE_HANDOFF.md and docs/SUITE_PARITY.md, then continue."

## In progress: the chat understanding informal English and Hinglish (approved by the user on 20 December, core change included)
**Why:** 29 hard informal messages were tried on `intents.v8`; 7 went to the right place. All six informal complaints were missed and would have reached
the AI, "i want to leave the company" was taken as a leave request, and "my manager keeps touching me" as a profile question.
**Design:** rules first. If no rule matches, a small multilingual sentence model on our own server compares the message with example sentences kept in a
policy file. Thresholds live in the policy file too. A guess never acts: it opens a card or asks "did you mean". A possible complaint is caught before any
LLM and the person is offered the private route. YAML rules still make every decision.
**Found on the way, fixed on the branch, still live until the next deploy:** a date the chat could not read was booked as tomorrow ("need leave on 24th"
booked the 21st). `core/leave_text.py` now asks instead.
**Measured so far (tuning set, not the held-out one):** `BAAI/bge-small-en-v1.5` (MIT, 67 MB, 2 ms) did best of four models; sure answers (score 0.78, gap
0.02) are right 93% of the time; informal complaints noticed 96%. Data and scripts: scratchpad `nlu/`.
**State:** built and tested on the branch; see `docs/CHAT_UNDERSTANDING.md`. Left: full check, deploy (needs `--memory 768m`), ask live, add to the video.
**Steps:** 1 test set (tuning and held-out halves, synthetic), 2 choose the model by measurement and check its licence, 3 `core/` matcher and the
`intents.handle` change in its own commit, 4 example pack with tests, 5 "did you mean" in the chat, 6 before and after numbers, 7 full check, server memory, deploy.

## Bills from a picture (branch `ocr`, by Tanisha Jayabalan): merged and corrected on 20 December
Code: `apps/api/routes/_receipt_text.py`, `Router.read_picture`, `tests/workflows/test_receipt_reading.py`. The server image now installs Tesseract.
Left: full check, deploy, try it live. The AI button stays hidden until `SETU_VISION_*` is set.

## To do later, only after the user authorises it: the bot in real Microsoft Teams
Asked for on 20 December; the user said to leave it until all other work is over. **Do not start it without their yes.**
1. The user starts a Microsoft 365 Business Basic trial (one month, needs a card, charges unless cancelled) under their own demo name, never TBO's or
   Darwinbox's. First check that the trial allows uploading a custom app; that is not confirmed.
2. With approval, a small `core/` change: check Microsoft's signed token, and send replies to Teams through a connector with a key per message.
3. Rebuild the chat cards as Adaptive Cards that submit, register the bot, upload `teams/manifest.json`, link the demo people, test.
The built-in Teams preview stays as the fallback.

## Done on 22 December (live)
- New hires sign in as themselves on their joining day (plan and open items: `docs/NEW_HIRE_SIGNIN.md`).
- Suspending a directory account really ends access, including open sessions.
- Teams view open to all 17 demo staff; viewing as someone else stays HR-only.
- "With my name or without?" before a harassment or bullying complaint is sent.
- 21 apps use our own drawn icons.
- Videos on the user's Desktop, folder "chatbot video": `HR_Autopilot_chatbot.mp4` (3.4 min) and `HR_Autopilot_new_hire_and_updates.mp4` (3.6 min). The full walkthrough video is the older one; re-record only when the user says so.
- Open: withdrawn offer → account off; HR head screen to grant a higher role.

## What the user asked for
- Cover every feature a suite like Darwinbox has, on top of what we have. Remove nothing.
- Study their interactive demos in Chrome, including the Microsoft Teams one. Made-up form details are fine.
- A side-by-side comparison of features at the end.
- The hackathon strategist agent reviews the work (`.claude/agents/hackathon-strategist.md`).
- Last: a small helper bot that takes people to the right feature.
- Keep this file current.

## Decided
- Same capabilities, our own design. No copying of their screens, artwork, text or branding; the user was told this.
- No changes in `core/`. New work goes in policies, workflows, skills, `apps/api/routes` and module pages.
- Commit as the user, with no AI co-author line. Synthetic data only. Never commit `Building Software Faster.pdf`.

## Done
- Feature checklist from the public product pages, and the strategist's review and build order (`docs/SUITE_PARITY.md`).
- `settlement@v3` and `exit@v3`: gratuity, PF and the due date follow the employee's state. Before, Dubai leavers were
  worked out on Indian rules. Test: `tests/workflows/test_settlement_by_state.py`.
- `reserved_decisions@v7`: expense, travel, attendance correction and pay review budget can only be approved by a person.

- New Home page (what waits for you, then every page you may open) and a search box (Cmd+K). Both read
  `apps/web/src/features.ts`; add a line there for every new page. The helper bot will use the same list.
- The red Approvals badge now counts only decisions this person can take.
- Full tests, `hrx validate` and `hrx test` passed on 19 December.

- **Attendance ("My time")**: check in and out, last 30 days, late, overtime and unpaid days by rule, holidays, the
  manager's team today, and corrections decided by the person's own manager. Files: `policies/attendance.v1.yaml`,
  `workflows/attendance_request.v1.yaml`, `apps/api/routes/attendance.py` and `_attendance_service.py`,
  `apps/web/src/pages/Attendance.tsx`, `tests/workflows/test_attendance.py`. Copy this shape for the next modules.
- **Everyone can check in and book their own leave.** The user said not to ask and to follow how such suites work, so the
  connector `hr.self` (domain `self_service`, `rbac@v6`) writes only a person's own events. Nobody got the wider `hr_record`.
- **Leave** (`Leave.tsx`, `_leave_service.py`, `leave_page.v1`, `leave.v3`): balances, calendar, half days, a check before
  sending, cancelling, optional holidays, the team's three weeks. `_work_calendar.py` says which days anybody works.
  Known limit: after cancelling, booking the same day again works on the page, but chat still says it is booked, because
  that check sits in frozen `core/intents.py`.
- **Expenses and trips** (`Expenses.tsx`, `_expense_service.py`, `expenses.v1`, `travel.v1`, `expense_claim.v1`,
  `travel_request.v1`): receipts, limits by grade, duplicates refused, advances taken off once. `approval_chains.v2` sends a
  manager's own request to their manager.
- **Payroll** (`Pay.tsx`, `_payroll_service.py`, `payroll.v1`, `payroll_run.v1`): HR prepares, Finance signs, payslips,
  tax choice. No bank is connected.
- **Pay review** (`PayReview.tsx`, `_pay_review_service.py`, `pay_review.v1` rules and workflow): managers propose for their
  own reports inside a budget, the HR Head then Finance approve, payroll uses the new pay from its start date. Demo salaries
  all sit at the middle of their range, so every guideline looks alike until ratings are published.

- **Helpdesk tickets** (`Tickets.tsx`, `_ticket_service.py`, `tickets.v1`): topic, team and time target by rule, replies, closing,
  a score, opening again. Private wording is refused and sent to Speak up, and is never stored.
- **Journeys** (`Journeys.tsx`, `_journey_service.py`, `journeys.v1`): dated tasks for the person, their manager and HR. Becoming
  a parent and coming back after a break are private: only the person can start them, and their manager cannot see them.
- **New joiners** (`Joiners.tsx`, `_joiner_service.py`, `joiners.v1`): HR starts onboarding for up to 25 people, once each, and
  anyone left out is named with the rule. Meera (USR-4821) sees a countdown and her own list before day one.
- **Phones**: the menu sits behind a Menu button.
- **Together** (`Together.tsx`, `_together_service.py`, `together.v1`): posts, polls, events, news and thanks. Five thanks a month;
  nothing that rates or pays people reads them (a test checks this). `_private_words.py` keeps complaints off the feed and out
  of tickets; use it on any new page where people type freely.
- **Pip, the helper bot** (`components/Pip.tsx`, `askFeatures` in `features.ts`): finds pages from a plain sentence and gives a
  short tour. No AI. To teach it a word, add the word to that page's `words` in `features.ts`.
- **Chat and Teams** (`chat_answers_daily.py`, `intents.v5`, `teams.v2`): answers for the new pages, never with pay figures.
  Complaint wording is now checked before "resign", so "I was harassed and want to resign" goes to a person, privately.
- **One-to-ones and development goals** (`OneToOnes.tsx`, `_one_to_one_service.py`, `one_to_ones.v1`): shared agenda and actions,
  private notes only their author can read, goals the manager agrees to. HR cannot open a meeting.
- **Referrals** (`_referral_service.py`, on the Careers page, `referrals.v1`): a colleague shares a link and the friend applies.
  Nothing about the friend is stored before that, and the hiring team is not told.
- **Succession** (`Succession.tsx`, `_succession_service.py`, `succession.v1`): people name people with a reason. The holder and
  the person named cannot see it. No AI.
- **Letters** (`Letters.tsx`, `_letter_service.py`, `letters.v1`): proof of employment, salary or address from the record with
  fixed wording, printable, with a code that confirms a letter is real without showing it.
- **Private facts and the history log**: `pdp.evaluate` logs every fact. For a private one call `evaluate_quietly`
  (`_quiet_rules.py`), and never put it in workflow inputs or event payloads, which are logged too.
  `test_private_facts_stay_out_of_the_log.py` reads the whole log.
- **What goes through the kernel**: pay, pay review, leave, expenses, check-in, exits, journeys, succession and letters (the
  last three with `_kernel_record.py`). Tickets, the feed, joiner answers, one-to-ones and referrals write their own tables directly, with a history entry. Say so if asked.
- **Data requests**: a new table with personal data needs a line in `_own_records.py`.

- **Tax proofs** (`_tax_proofs_service.py`, `TaxProofs.tsx`, `tax_proofs.v1`, `reserved_decisions.v8`): HR operations checks each
  paper; from January only accepted amounts lower tax. Files are kept by `_files.py`: reuse it for feed photos.
- **Goals** (`_goal_progress_service.py`, `GoalPlan.tsx`, `goals.v1`): progress, activities, work handed to a team. Never read by ratings.
- **Side panel** (`components/SectionPanel.tsx`): the menu beside each page. A new page needs its id added to `SECTIONS`.
- **Feed groups and photos** (`together.v2`, `_files.py`): group posts and photos reach members only; hidden place and time are removed.
- **Company policies** (`_handbook_service.py`, `Handbook.tsx`, `handbook.v1`): read to the end, sign, a change is signed again.
- **Acting for yourself**: use `acting(k, user, person_id)` from `_kernel_record.py`, not `k.principal`. Priya looks after other
  departments, so the kernel used to refuse her own check-in, leave and claims.
- **Feedback for reviews** (`_feedback_service.py`, `Feedback.tsx`, `feedback.v1`): the employee names people, the manager agrees,
  answers fill the manager's form. Only the manager reads the words. `performance._open_item(own=)` shows each person their own task.
- **Joiner form in sections** (`joiners.v2`, table `joiner_sections`): seen by the joiner and HR only, never the manager.
- **My dashboards** (`_dashboard_service.py`, `dashboards.v1`): stores questions, not numbers; each reader's own access applies.
- **Automations** (`_automation_service.py`, `automations.v1`): clicks become `workflows/auto_*.yaml` through `apps/api/workflow_files.py`,
  the same checks as the workflow editor. A demo reset moves those files out. Never commit an `auto_*.yaml`.
- **Interviews** (`_interviews_service.py`, `Interviews.tsx`): own rounds only; others' feedback is hidden until yours is in; the offer
  preview renders the workflow's own `send_offer` text.
- If a browser check shows old code, a leftover server of ours may hold port 8012: check with `lsof -iTCP:8012`, then stop it.
- **iCloud warning**: the repo sits on a Desktop that syncs to iCloud, and the disk is about 98% full, so macOS offloads project files
  and tests or builds hang at 0% CPU. Check with `find .venv -type f -flags +dataless | wc -l`. Keep the Python and node tools outside
  Desktop (a venv and a copy of `apps/web` in a temporary folder), then copy the built `dist` back.
- **REA**: 7.1.0, updated from its official repo on 20 Dec, in `~/rea`, linked from `~/Desktop/rea`. Its MCP server starts; restart the session (or reconnect `/mcp`) to get
  its tools. From the command line: `cd ~/rea; PATH=$PWD/.node/bin:$PATH node scripts/rea.mjs capture-browser-scenario <file.json> --detail complete --format json`.
  Used once on the public pages: it listed exactly 17 demos, the same 17 we work from. Those pages hold only a headline each; the tours are behind the form, so they are
  watched in the user's Chrome.
- **Core HR tours, what each says it covers:** audit readiness (changes that take effect on a date for departments, profiles, jobs and pay; a profile as it was on a date; reports
  as of a date; an audit page with email logs); global workforce (profile fields by country, several languages); hierarchies (people, departments and positions as three charts);
  job or position hiring (the staffing model). Only the opening steps of these four were watched.
- **Demo check**: the links are the 17 on the interactive-demos page. Time and attendance: start of the employee leave part and the first
  manager steps (task box, check-in requests, overtime) seen. Built from it: rules per leave type, approvals grouped by kind.
  Deciding several leave or attendance requests at once is built (`decide_together.v1.yaml`, one receipt each). Handing leave, attendance and travel
  approvals to a stand-in is built (`stand_in.v1.yaml`, `_stand_in_service.py`): it adds the stand-in to the request's approval chain, so
  `core/` is unchanged. Downloading the everyday requests as a sheet,
  filling in decisions and importing it is built (`decisionSheet.ts`, same route).
- **Compensation demo** walked to near the end. Built from it: pay review v2 (place in range before and after, teammates on the same grade, the HR
  Head moves unspent budget). Not built: separate plans for variable pay and long-term rewards, pay growth charts.
- **Payroll demo**, employee side walked as far as loans. Built from it: My pay package (history and parts) and Month by month (signed payslips, download).
  Also built: the tax working line by line, a loan's instalments, and the pay run check (people, undecided requests, changes to pay,
  this month against the last signed one, download of the salary list).
  Not built: flexible pay parts, pay groups, leaving one person out of a run, uploading a sheet of extra payments.
- **Dates in tests**: a full check failed on a Sunday because a test used tomorrow's date. Run checks with that in mind.
- **Travel demo**: it stops at its Employee/Manager choice; the buttons do not respond in Chrome, even after a reload. Built from its first screen and
  the gaps list: several cities, hotel nights, fellow travellers (travel v2, travel_request v2). Try the demo again later.
- **Talent demo**, first part walked (skills, career plan, 360 report, start of the development plan). Built from it: skill levels 1 to 5, where a skill was
  learned, and the level the next role needs (career v2). Not built: a chosen target role with a date, a chart of 360 scores. Still to see: manager,
  talent review, succession and skills topics.
- **Where the work happens now (20 Dec 2026):** the Mac's disk is 99% full, so iCloud keeps moving files in `~/Desktop/Darwin` off the disk, git's
  own files included, and commands there hang or crash. Work is done in a clone outside iCloud (`mirror` in the session scratchpad) and checked by
  `check3.sh`, which pushes to `feature/suite-parity`. If the scratchpad is gone, clone that branch from GitHub into a folder outside Desktop and
  Documents. The Desktop copy is brought up to date with `git pull`.
- **Helpdesk demo**, chat topic walked to checking a ticket's status; the Helpdesk module topic not seen. Built from it: the chat drafts a ticket (topic by
  rule, no AI) and the person sends it.
- **Look comparison, started 20 Dec 2026.** Done against the helpdesk demo (their newest design): side bar of icons that widens, rounded search, greeting
  card with slides, task rows, one column of quick requests. Next: profile, leave, attendance, pay, performance, recruitment, helpdesk, all apps.
  Profile, leave and pay looked at: structure already matches (person card, side panel, tabs). The thanks report counts by group only and cannot be
  opened to names; `test_together.py` guards who may read the feed, so think before adding a reader.
- **Strategist review, 20 Dec 2026.** In order: the two kernel fixes in `CORE_REQUESTS.md` (need Sumeet's yes); check that a person with no state on
  record is stopped before payroll, not taxed on default rules; check that small-group scores in Engagement can't be worked out by subtraction;
  `make bench` for exit v4, payroll and expenses; README and PROGRESS (test count, versions, AI tool declaration); rehearse a third unseen change.
  It advised dropping VibeX, travel and bills from a photo. **Sumeet decided on 20 Dec: every Darwinbox feature and the matching layout stay in, no compromise.**
  The two kernel fixes still wait for a clear yes.
- **One tab style** on every page (`Tabs` in `components/Pretty.tsx`). Hiring and all apps compared: structure matches.
- **VibeX demo** plays (start at (901,558), then Right with 5 s waits). Employee side seen up to Groups. Built on Together: three columns, saved posts,
  my activity, following, kinds of post, ideas to start from, see more, pin, report to HR, welcome and congratulate. Birthdays stay out on purpose (a date
  of birth is private). Admin side (second button on the start card, (858,670)) seen to the
  report decision; built: report reasons, HR keeps or takes down, scheduled posts. Left to see: post approval, group pages, awards column.
  **Next demos:** Studio, employee experience, core HR role access, travel; then the half-seen manager and admin sides. Not built: emoji picker, translating a post, followers list.
- **Studio demo** has three parts: API Management (649,578), Connector Library (785,578), Automation Hub (920,578). Library seen to recipes; built a
  ready-made automations tab and system search. **API access is built** (Automations, "Keys for other systems";
  `outside_access.v1`, `_outside_service.py`): totals only, small groups joined, key shown once, hourly limit, switch off. One more public route in `auth.py`.
  Automation Hub and the rest of API Management not seen yet.
- **Employee experience demo** only bundles others; new in it were Rewards & Recognition (883,547) and Surveys (576,509). Rewards seen to "Recognise"; Awards now
  has points earned, used and left, the quarter's thanks and the latest ones. Left to see: its Insights tab, and Surveys.
- **Strategist's two checks, done.** Payroll: confirmed and fixed (`payroll.v3`, PR-G8 stops a person with no state on record). Engagement: not a leak. Each group
  answers its own survey, hidden groups are left out of the company figure, so there is no remainder to work out.
- **Core HR demo** topics: Organization Hierarchies (586,478), Job vs Position Hiring (757,478), Role-Based Access (910,478), Audit Readiness (790,515),
  Global Workforce (916,515). Role access seen to making a "user assignment" (a named group by unit, office and type that policies are tied to). Built: "Who can
  see what" (`access_view.py`, `Access.tsx`). **Not built: named groups of people that a policy or survey can be pointed at.** Audit Readiness and Global
  Workforce not seen. Known flaw: Pip can cover a bottom-right button on a short page.
- **Also 20 Dec:** headcount as it was on a past day; Emails sent tab on the History log (`emails.py`, who and about what, never the words); pictures on dashboard cards.
- **Built since:** attendance, review stage and goal progress reports with two dashboards; payroll checklist (`payroll_checklist.v1`, `_payroll_checklist_service.py`); groups of people for
  surveys (`people_groups.v1`, `_people_groups_service.py`, on the Pulse surveys page).
- **Surveys tour seen to the end** (demo page is `/interactive-demos/employee-experience-suite`). Built from it: one question at a time in words, how many took part, positive and negative
  bars, a reminder to the whole group (never only to those who have not answered), closing early (`pulse.v2`). Left out on purpose: aiming a survey by gender, naming who answered, and
  respondents from outside the company.
- **Recognition and Studio Automation Hub tours seen.** Built: automations kept to a department, office or grade, and a trial run that sends nothing (`automations.v3`). Their own example
  shortlists by "Education Tier = 1"; rule AU-G8 refuses any condition like that, which is worth saying on stage. Not built: loops, code steps and other companies' apps in a flow.
- **Travel and Expense tour seen** (its first choice never opens; use the step menu at the bottom left of the player). Built: an overview, a meal shared with colleagues that nobody can
  claim twice (`expenses.v3`), travel preferences that reach the travel desk and not the manager (`travel.v3`). Not built: cost-centre splits, booking agents.
  Every page now opens at its top, and the phone header takes two rows.
- **Attendance manager tour seen** (step menu). Built: a manager plans shifts for several of their own people from the weekly table, and a day off for working on a day off (`hours.v2`,
  event `day_off.given`). Left out on purpose: approving many requests with one click, because each of our approvals shows its facts.
- **Every demo now opened; features closed on 20 Dec.** Leave manager, API management and succession tours held nothing new.
- **Teams look and alignment (20 Dec, evening).** Chat and Teams share `ChatWindow.tsx`; Teams adds the purple bar, app strip and tabs. Nine cards work inside the chat
  (`ChatCards.tsx`, rules in `teams.v3`). All controls are one height. `align.mjs` measured 53 pages. Checked and live at `ccdbbda`. The video on the Desktop was re-recorded on this version (23.4 minutes, 32 chapters).
- **Live since 20 Dec, 19:11.** `main`, `deploy` and the server were at `6e28330`. Video: `~/Desktop/HR_Autopilot_full_walkthrough.mp4`. Testing the live site found that asking "If I resign, how long is
  my notice?" started a resignation, and "How do I apply for leave?" booked a day. Fixed in `intents.v7`: a question starts nothing (`test_chat_questions.py`).
  Roll back on the server: container `setu-old`, image `setu:before-suite`, data in the newest `/opt/setu/var.bak-*`.
  **Earlier plan, now done:** full checks, the detailed narrated video of every feature, then merge to `main` and deploy (the owner has said yes, once everything passes and the video is made).
- **After the strategist's review (20 Dec):** `settlement.in.v5` + `exit.v5` (gratuity after one year on a fixed term), `org.v2` (fixed_term type), `leave_page.v2` and `expenses.v2`
  (limits moved out of code), history entries for saved reports and pinned stories, a second table in `make bench`, README, PROGRESS, DEMO_SCRIPT and the guides rewritten.
  Final dues: two days (`state_rules.v2`). **Owner's decisions, 20 Dec:** nothing about AI assistants goes in the README. Order: finish features and layout, full checks, a detailed
  narrated video of every feature, then merge to `main` and deploy.
- **The frame** (`App.tsx`, end of `styles.css`): a dark band across the top joined to the side bar, large picture tiles for apps, and the demo controls behind a "Demo"
  button. Pictures of ten pages: `~/Desktop/HR_Autopilot_pictures`. Any guide that says "Demo controls bar" must now say to press Demo first.
- **Job on a past day** (`_past_profile.py`, profile > History): undoes the recorded moves. Covers job, grade, department, office, company and manager; pay is not covered, and the
  demo people have no moves yet, so seed one or two before showing it. The org chart already had people, department and position views.
  Still missing from the audit tour: reports as of a date, changes set to start on a later date, emails listed in the audit page.
- **Reports v3, dashboards v3:** hiring (stages, applicants) and pay (by month, by group, unpaid days). `only_for` in the pack keeps a report to fewer roles; pay is
  for HR head, HR operations and Finance. A small group's pay is hidden, and so is the total beside it. Helpdesk messages can carry a picture or PDF.
  Still missing: attendance and performance dashboards, payroll checklist, named groups of people.
- **Kernel fixes done**: India date and chat rebooking, each its own commit with tests. So `core/` now differs from main: say "two engine bug fixes".
- **People analytics demo**: headcount dashboard walked to the end; cost, attrition, recruitment, performance, storyboards and search topics not opened.
  Built from it: seven ready-made dashboards (dashboards v2) and four reports (reports v2: length of service, tickets, tickets in time, thanks).
  Missing: ready-made recruitment, pay cost, attendance and performance dashboards; the demo data has only two tickets. Left out: headcount by gender,
  nationality and age (we do not hold them for reporting).
- **Engage demo**, index and action plan topic walked to the theme details; the Surveys topic not seen. Built from it: Engagement page
  (index, trend, themes, heatmap, taking part, action plans with an owner) from closed pulse surveys. Left out on purpose: scores by job title and
  length of service, and AI impact analysis. Press the demo keys one at a time, or the player goes blank.
- **Journeys demo**, employee side walked to starting a journey. Built from it: card gallery, common questions, progress bar, four more journeys (journeys v2).
  Not built: reference files on a journey, writing your own journey. Manager side not seen.
- **Succession** now sets the people named side by side (facts only, no score or ranking), from the talent demo.
- **Languages**: `languages.ts` and one JSON file per language; wrap words in `t("…")` and add them to every file. Rules, questions to
  approvers and the history stay in English on purpose. The Hindi and Tamil need reading by a native speaker.
- **Second managers** (`second_managers.v1.yaml`, `_second_manager_service.py`): see days away, offered first for feedback, approve nothing.
  Never read this table in anything that grants access or a decision.
- **Loan at exit** is built: exit v4 (`confirm_loan`, only when `has_loan`), settlement v4 (leave payout only, at most half, never gratuity),
  pay extras v2 (no new loan while leaving). The figure always comes from the pay runs (`confirming_loan`). Counsel to confirm the limit.
- **Known limit**: `core/clock.py` gives today's date in UTC, so from midnight to 5:30 am in India the app still shows yesterday.
- **Background jobs**: `apps/api/background.py` (outside `core/`). Add a job there if it is safe to call twice.
- A rule file dated later than the test clock does not apply yet: date new versions 2026-12-01.
- `intents.v7` recognises "keeps harassing me" and similar, which v5 missed.

## How to test and push
Commit, then run the full suite on that commit, `hrx validate` and `hrx test`, and push only if all pass.
Each module has a test file in `tests/workflows/` (leave_page, expenses, payroll, attendance).

## Waiting on the user
- The user filled in the form for the Teams demo on 19 December and it was walked in full; notes are in
  `docs/SUITE_PARITY.md`. Each other demo may ask for its own form: the user fills it in, we never work around it.
  Once that was done, the attendance demo opened without a form too. Still to walk: the manager parts of attendance and
  leave, then the other 15 demos. The yellow panel's arrow button lists a demo's topics.
  The user went to sleep on 19 December and asked us to carry on with everything without them.
  In a demo, the right arrow key moves to the next step. Use only Chrome on the user's own Mac.

## Next
**User's instruction, 19 December: every feature in the interactive demos must be there, and the layout should feel like
that kind of suite.** Walk the unopened demos (core HR, performance, recruitment, onboarding, analytics, talent, employee
experience, Studio), then build the gaps in `docs/SUITE_PARITY.md`. Layout: slim icon sidebar, home with tasks and quick
requests, an all-apps screen. Keep our own colours, icons, artwork and wording; never clone their screens.
Done: sidebar, home, all apps; core HR demo, people view walked; org chart rebuilt with people, department and position
views. Not built from it: dotted-line managers. Talent demo: topics seen are profile,
review, career, succession, development plan, skills; talent grid built (`talent_review`). Every remaining demo opens without
a form; click Begin, then the right arrow. Still to walk: role access in core HR, the rest of talent, then performance,
recruitment, onboarding, employee experience, Studio. Analytics: topics seen; storyboards built as Stories (`stories`).
Studio (3 parts: API management, connector library, automation hub): an automation has a name, an owner project, people to
tell when it fails, and a starting point (by hand, on a schedule, on an event, web call, email). Ours is YAML only: to build,
a page that makes one, checked by the same validator. Employee experience: surveys, engagement index, journeys, feed,
assistant, helpdesk, rewards. Rewards show badges and values received and recent activity.
Demos walked on 20 December: onboarding to the end; performance (goals, start of 360 feedback, calibration); recruitment as a
recruiter. Not seen: self review, recruitment head and candidate, role access in core HR, and the later steps of the
demos listed as "in part" in `docs/SUITE_PARITY.md`.
**Build next, in order:** the words inside each page in Hindi and Tamil.
Then the smaller gaps in `SUITE_PARITY.md`, the demo parts not seen yet, and a page-by-page comparison.

## Good to know
- Full tests take about 5 minutes: `.venv/bin/python -m pytest -p no:hypothesispytest -q`, then `hrx validate` and `hrx test`.
- An older REA copy is in `~/Desktop/Vault/rea`. The one the connection uses is `~/rea` (see above).
- The live site runs `main`. This branch is not deployed.
