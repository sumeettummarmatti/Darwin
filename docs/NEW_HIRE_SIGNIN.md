# New-hire sign-in — plan (from the hackathon-strategist review, 2026-12-22)

Goal: a hired candidate can sign in as an employee, for real, not as a demo shortcut.
Branch: `feature/new-hire-signin`. Go live only after `check3.sh` passes (user approved deploy).

Done / to do:
- [x] Directory mock: suspension marks the account `suspended` (mocks/tbo.py), account stores `employee_ref`.
- [ ] onboarding v4: pass `employee_ref` to create_account; add `send_activation` step (mail connector,
      key `onb:{{subject.id}}:activation:v4`, compensation). Keep v3 untouched.
- [ ] Directory connector: `set_credential`, `verify_credential`, `get_account` actions (manifest + connector + mock).
      One-time activation code: expires, single use, stored hashed. Password stored hashed (PBKDF2), per account.
- [ ] policies/joiners vN: `signin_opens` rule (start date) — sign-in refused before it. No date logic in Python.
- [ ] Core (own commit): kernel user list = seed users + active directory accounts whose sign-in has opened;
      suspended accounts drop out at read time, so open sessions stop working too.
- [ ] apps/api auth: per-account password for hires; shared demo password only for seed users behind demo flag;
      `/api/auth/switch` and `/api/auth/accounts` list seed accounts only.
- [ ] Teams link for hires from the store, not the static YAML.
- [ ] Withdrawn offer: `hire.offer_withdrawn` compensates onboarding → account suspended.
- [ ] reserved_decisions v10: `access.grant_role` reserved to hr_head, with tests.
- [ ] Tests: N retries ⇒ one account; withdrawn ⇒ no sign-in; suspended session refused; code single-use;
      hire cannot hold reserved verbs; before start date refused.
- [ ] Docs: PROGRESS.md, SUITE_HANDOFF.md, TRY_IT.md.
