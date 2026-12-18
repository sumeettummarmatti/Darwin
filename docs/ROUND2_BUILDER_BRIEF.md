# Round 2 builder brief (read fully before writing code)

You are building one module of HR Autopilot, an AI-native HRMS for the TBO VoyageHack 4.0 finale.

**Judging weights:** governance 20%, extensibility 20%, automation 20%, cost 15%, engineering 15%, experience 10%.

**Read first:**
- `CLAUDE.md`: hard rules; breaking one is a bug.
- `DESIGN.md`
- `docs/DEVGUIDE.md`, especially the last section, "Adding a whole module".
- `PROGRESS.md`
- the files your task names

## Where things go (never edit a shared file unless your task says so)

| What | Where |
|---|---|
| API routes | `apps/api/routes/<module>.py` with `router = APIRouter(prefix="/api/<module>")`. Loaded automatically. Reach the platform with `from apps.api.routes import kernel`. |
| Screens | `apps/web/src/pages/<Module>.tsx` plus one entry in `apps/web/src/modules.ts` (id, label, icon from lucide-react, group, roles, component) |
| Demo data | `tools/seed_modules/<module>.py` with `def seed(kernel) -> dict`. Use your own ID prefix (e.g. `EXC-`, `PRF-`, `REQ-`) so IDs never clash. People already seeded: `EMP-3310`, `EMP-4821`, `EMP-2207` plus generated `EMP-*`. Users are in `data/seed/users.yaml`. |
| Rules | `policies/<module>.v1.yaml` with a populated `tests:` block (see the existing packs for format) |
| Processes | `workflows/<module>.v1.yaml` (copy patterns from `workflows/exit.v1.yaml`, `onboarding.v3.yaml`, `probation_confirmation.v1.yaml`) |
| AI steps | `skills/<name>/manifest.yaml` + handler (copy `skills/helpdesk_answer` or `skills/exit_prepare_packet`). Minimal `inputs:`, small tier. |
| Tests | `tests/workflows/test_<module>.py`, using the `kernel` fixture and `settle()` from `tests/conftest.py`; and/or `tests/contract/` style with TestClient |

## Person-only decisions

These live in `policies/reserved_decisions.v5.yaml`; read it. Existing actions you will use:
- Exit:
  - `exit.clearance_it` (it_lead)
  - `exit.clearance_admin` (admin_ops)
  - `exit.clearance_hr_ops` (hr_ops)
  - `payroll.sign_off` (finance_controller)
  - `discipline.terminate` (hr_head, then legal): **always both for every involuntary exit; no policy may relax it**
  - `exit.accept_resignation`
- Performance:
  - `perf.goals_approve`, `perf.rate`, `perf.calibrate`, `perf.final_rating`
  - `discipline.pip_initiate`, `perf.pip_outcome`
- Hiring:
  - `hire.reject_candidate`, `hire.final_decision`
  - `hire.offer_approve`, `hire.extend_offer`
  - `headcount.approve`
- Career: `career.approve_move`

**Demo users:**

| User | Role |
|---|---|
| USR-101 | HR business partner |
| USR-103 | HR Head |
| USR-104 | Finance |
| USR-102 | hiring manager + reporting manager |
| USR-111 | manager |
| USR-110 | talent acquisition lead |
| USR-105 | Legal |
| USR-109 | IT |
| USR-112 | Admin ops |
| USR-113 | HR ops |
| USR-114 | dept head |
| USR-3310, USR-2207 | employees |

**If you need a new reserved action:** do not edit v5. Add it to `docs/CORE_REQUESTS.md` and mention it in your final report. The coordinator merges these.

## Non-negotiables

- **Do not edit:**
  - `core/**`
  - `apps/api/server.py`
  - `apps/web/src/App.tsx`
  - `policies/reserved_decisions.*`
  - `policies/rbac.*`
  - `policies/intents.*`
  - `tools/seed.py`

  Exception: your task explicitly says you may. If you are blocked, write to `docs/CORE_REQUESTS.md` and work around it inside your module if that is safe, or stop.
- Rules (numbers, days, thresholds, eligibility) go in YAML packs, never in Python `if`s or prompts.
- The AI drafts, summarises, classifies and ranks. It never approves, rates, rejects or decides.
- Every action that changes something has an `idempotency_key`; retries reuse it.
- Synthetic data only: fictional Indian names, fake IDs.
- Screens use plain friendly English. Never show internal codes like `PENDING_ACK`, `exit.clearance_it` or `EMP-`-style IDs as the main label. Follow the look of existing pages (`apps/web/src/styles.css` classes: `page-head`, `panel`, `panel-pad`, `t`, `btn`, `btn primary`, `row`, `stack`, `split`, `notice`, `refusal`, `small muted`). Use helpers from `apps/web/src/components/Pretty.tsx`. Empty states tell the user what to do.
- Backend routes accept `user_id` the same way existing routes do (see how `/api/queue` and `/api/intent` take `user_id`), so the login work can tighten it later.

## Tests and limits

- The machine is low on memory. Run only:
  - `.venv/bin/python -m pytest -q tests/workflows/test_<yours>.py tests/policy`
  - `.venv/bin/python -m tools.hrx validate`
  - `cd apps/web && npx tsc --noEmit -p .`

  Do **not** run the full suite or `npm run build`; the coordinator does that at merge.
- Each test file covers:
  - the happy path;
  - a 5x retry storm producing exactly one side effect;
  - the AI being refused your reserved decisions;
  - one failure or edge case.

## Finishing

- Commit on your worktree branch in small scoped commits with imperative subjects prefixed by module (e.g. `exit: clearance task cards`). Use the existing git identity; don't change git config; don't add co-author trailers. Do not push and do not merge to main.
- Add a section to `docs/DEVGUIDE.md` titled "Module: <name>". List the files added and the wall-clock time you took (measure from start to finish; don't invent it). Add a 30-second demo path to `docs/TRY_IT.md`.
- **Final report (under 300 words):**
  - branch name and commits;
  - what works;
  - what is not done;
  - any requests in `CORE_REQUESTS.md`;
  - the demo path.
