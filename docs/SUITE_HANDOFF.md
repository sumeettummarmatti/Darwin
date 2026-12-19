# Handoff: suite build (read this first when you switch account)

**Updated:** 19 December 2026. **Branch:** `feature/suite-parity`. `main` is the stable version that is live; leave it alone.
To continue, tell the new session: "Read CLAUDE.md, docs/SUITE_HANDOFF.md and docs/SUITE_PARITY.md, then continue."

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
- `reserved_decisions@v6`: expense, travel, attendance correction and pay review budget can only be approved by a person.

- New Home page (what waits for you, then every page you may open) and a search box (Cmd+K). Both read
  `apps/web/src/features.ts`; add a line there for every new page. The helper bot will use the same list.
- The red Approvals badge now counts only decisions this person can take.
- Full tests, `hrx validate` and `hrx test` passed on 19 December.

- **Attendance ("My time")**: check in and out, last 30 days, late, overtime and unpaid days by rule, holidays, the
  manager's team today, and corrections decided by the person's own manager. Files: `policies/attendance.v1.yaml`,
  `workflows/attendance_request.v1.yaml`, `apps/api/routes/attendance.py` and `_attendance_service.py`,
  `apps/web/src/pages/Attendance.tsx`, `tests/workflows/test_attendance.py`. Copy this shape for the next modules.
  Open: people without HR-record access (managers, IT, Finance) cannot check in, because that means widening
  `role_domains` in the rbac pack, which is the user's call. Still to build: shift change, planned overtime, choosing an
  optional holiday, the leave page, Teams cards.

## Waiting on the user
- The user filled in the form for the Teams demo on 19 December and it was walked in full; notes are in
  `docs/SUITE_PARITY.md`. Each other demo may ask for its own form: the user fills it in, we never work around it.
  Once that was done, the attendance demo opened without a form too. Still to walk: the manager parts of attendance and
  leave, then the other 15 demos. The yellow panel's arrow button lists a demo's topics.
  The user went to sleep on 19 December and asked us to carry on with everything without them.
  In a demo, the right arrow key moves to the next step. Use only Chrome on the user's own Mac.

## Next
1. The leave page (balances, calendar, half days, request), then expense and travel, payroll, compensation.
2. The rest of the build order in `docs/SUITE_PARITY.md`.

## Good to know
- Full tests take about 5 minutes: `.venv/bin/python -m pytest -p no:hypothesispytest -q`, then `hrx validate` and `hrx test`.
- REA is in `~/Desktop/Vault/rea`, but its connection points to the old `~/Desktop/rea`, so it does not start. Not needed.
- The live site runs `main`. This branch is not deployed.
