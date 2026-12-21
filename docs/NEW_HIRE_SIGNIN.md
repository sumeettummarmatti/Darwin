# New-hire sign-in — plan (from the hackathon-strategist review, 2026-12-22)

Goal: a hired candidate can sign in as an employee, for real, not as a demo shortcut.
Branch: `feature/new-hire-signin`. Go live only after `check3.sh` passes (user approved deploy).

Done / to do:
- [x] Directory mock: suspension marks the account `suspended` (mocks/tbo.py), account stores `employee_ref`.
- [x] onboarding v4: pass `employee_ref` to create_account; add `send_activation` step (mail connector,
      key `onb:{{subject.id}}:activation:v4`, compensation). Keep v3 untouched.
- [x] Directory connector: `set_credential`, `verify_credential`, `get_account` actions (manifest + connector + mock).
      One-time activation code: expires, single use, stored hashed. Password stored hashed (PBKDF2), per account.
- [x] policies/joiners vN: `signin_opens` rule (start date) — sign-in refused before it. No date logic in Python.
- [x] Core (own commit): kernel user list = seed users + active directory accounts whose sign-in has opened;
      suspended accounts drop out at read time, so open sessions stop working too.
- [x] apps/api auth: per-account password for hires; shared demo password only for seed users behind demo flag;
      `/api/auth/switch` and `/api/auth/accounts` list seed accounts only.
- [x] Teams link for hires from the store, not the static YAML.
- [ ] Withdrawn offer: `hire.offer_withdrawn` compensates onboarding → account suspended.
- [x] reserved_decisions v10: `access.grant_role` reserved to hr_head, with tests.
- [x] Tests: N retries ⇒ one account; withdrawn ⇒ no sign-in; suspended session refused; code single-use;
      hire cannot hold reserved verbs; before start date refused.
- [ ] Docs: PROGRESS.md, SUITE_HANDOFF.md, TRY_IT.md.

Notes on what shipped:
- Activation is asked for at first sign-in ("First day here?"), not sent by onboarding: the code is only
  useful once sign-in opens, and the directory emails it itself, so it never passes through our app.
- Staff never see a code: /api/mocks/records hides it. `/api/demo/inbox` stands in for the hire's own
  mailbox and exists only while demo mode (SETU_DEMO_SWITCH) is on.
- Lockout after `wrong_tries_before_lock` wrong tries in an hour (joiners v3), counted from the audit log.

Still open:
- Withdrawn offer: no `hire.offer_withdrawn` event exists yet, so a withdrawn hire's account is not
  switched off automatically. Until it is, HR suspends the account (exit suspend step / directory).
- A screen for the HR head to grant a higher role (the reserved entry exists; there is no UI yet).
