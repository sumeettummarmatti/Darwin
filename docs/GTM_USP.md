# HR Autopilot: go-to-market and USP

## The one-line USP

**An HRMS where AI does the routine work, people own every decision that matters, and every rule, approval and process is configuration. TBO can add the next HR module in days, without buying a new licence.**

## 1. The problem TBO described

From the Round 2 meeting with TBO's HR and technology teams:

| Pain today (Darwinbox) | What it costs TBO |
|---|---|
| Each module is priced and configured separately | New needs wait for a licence and a vendor project |
| Configuration is dated; state rules (F&F, PF, gratuity, leave) are hard to change | HR works around the tool in spreadsheets |
| Approval hierarchies are rigid | Approvals don't match how departments and regions actually work |
| Exit clearance happens in emails and chats | Full and final settlement slips past the 2–3 day target with no visibility of why |
| Reports are hard to get | HR waits for exports instead of answering questions |
| AI is bolted on, not built in | No trustworthy automation for screening, grievances or queries |

## 2. What we offer instead

Three things together make HR Autopilot different, rather than just a cheaper Darwinbox.

**1. One engine, every module.**
- Onboarding, exit, leave, performance, recruitment, grievance and the rest are all built on the same kernel. Each module is a workflow file, a rules file, an optional AI skill and a screen.
- A new module doesn't need a new product. We measure how long each one takes to add and publish it in `docs/DEVGUIDE.md`.

**2. AI that is safe to switch on.**
- People hold every decision with legal, money or career impact: ratings, terminations, offers, F&F sign-off. The approvals list enforces this in the engine, so it doesn't depend on screen design.
- Every AI step is metered in rupees, logged in a tamper-evident history, and routed rules-first, then small model, then large model only on a measured trigger.

**3. Configuration HR can own.**
- Rules per state and entity, approval chains per department and region, and the workflows themselves are edited on screen and checked before going live.
- Each change is versioned, and every decision records the version it used. An approval chain is fixed when a case reaches its approval step. The F&F rule follows the employee's last working day, so cases still serving notice get the new rule and a running F&F clock keeps its date.

## 3. Pricing model

Darwinbox-style pricing grows with **modules × employees**. Ours grows with **usage**, because that's where our costs actually are.

| Component | How it's charged | Why |
|---|---|---|
| Platform | Flat yearly fee per legal entity, with all modules included | No per-module gate; adding a module is a configuration exercise |
| AI usage | Pass-through at measured cost plus a fixed margin | Model spend is measured per run (see below), so TBO sees exactly what it pays for |
| Optional services | Fixed-price packages: data migration from Darwinbox, building custom modules | One-off, not recurring |

**Measured AI cost per process, from `make bench` on the synthetic dataset.** Each column is one bench profile; the two are never mixed in one figure.

| Process | ₹ per run (median), Groq models: [`bench/results/groq.md`](../bench/results/groq.md) | ₹ per run (median), offline simulator: [`bench/results/latest.md`](../bench/results/latest.md) |
|---|---|---|
| Onboarding | ₹0.040 | ₹0.0046 |
| Exit | ₹0.014 | ₹0.0049 |
| Helpdesk answer | ₹0.009 | ₹0.0028 |
| Leave | ₹0 (rules only) | ₹0 (rules only) |

The Groq column is what real models cost at Groq's rate card; the simulator column prices the simulator's token counts at the rate card in `config/routing.yaml`, so it is a lower bound, not a forecast. The Groq run is from 19 Dec; all 50 model calls in it were answered by Groq.

Monthly projection at the **assumed** volumes in `config/costs.yaml`, including a hosting share: **₹6,536 a month** on the Groq profile (**₹6,511** on the simulator). Almost all of it is the assumed hosting share. This uses placeholder volumes, and we'll re-run it on TBO's real headcount and volumes once they're shared. AI spend is a rounding error next to licence costs. The real saving is the per-module licences and the HR hours spent on manual follow-up.

## 4. Rollout plan for TBO

```
 Month 0       Month 1             Month 2–3                  Month 4+
 ─────────     ─────────────       ───────────────────        ─────────────────────
 Import org    Pilot: one legal    All Indian entities;       Overseas entities;
 + people      entity, 3 modules   payroll integration        new modules on request
 (importer)    (exit, leave,       (not replacement);         (succession, LMS)
               helpdesk)           Teams bot for everyone
```

1. **Import:** load TBO's org hierarchy and employee data with the importer. It validates the data, shows a dry-run report, and re-imports without creating duplicates.
2. **Pilot:** start with exit (the F&F SLA is TBO's sharpest pain), leave and the helpdesk, in one entity. Success measures:
   - F&F within 3 days for 90% of exits;
   - at least 70% of helpdesk queries answered without a person;
   - zero reserved decisions taken by AI (provable from receipts).
3. **Scale:** add entities and switch on performance and recruitment. Integrate with the existing payroll provider rather than replacing it.
4. **Extend:** TBO's own team adds modules with the developer guide. We train two internal "module builders".

## 5. Why TBO can trust it

- **Governance:**
  - a reserved-decisions list enforced in the engine;
  - receipts for every human decision;
  - an emergency stop and circuit breakers per workflow;
  - a hash-chained history log.
- **Privacy (DPDP Act):**
  - personal data masked before any model sees it;
  - purpose limits, retention sweeps and access requests;
  - anonymous channels that only show themes once at least 5 people raise them.
- **Engineering:**
  - every action has an idempotency key, so retries never double-book or double-pay;
  - post-state is verified by reading it back;
  - chaos and retry-storm tests.
- **No lock-in:** changing model vendor is a config change, and rules and workflows are plain YAML files TBO owns.

## 6. Roadmap (honest about what's next)

| Next | Why it's later |
|---|---|
| Succession planning and talent pools | TBO said this can come after the core lifecycle |
| Payroll engine | Integrate with the existing provider; rebuilding it adds risk without value |
| DLP check during notice period | Waiting on TBO's legal team |
| Learning management | Partner or integrate |
| Microsoft Entra ID sign-in | Demo login today; Entra ID is a connector still to be built |

## 7. Risks and how we handle them

| Risk | Mitigation |
|---|---|
| AI makes a wrong call | The AI can't decide anything reserved; low confidence routes to a person with a context packet |
| Model cost spikes | Per-run budgets, a rupee meter on every call, rules-first routing |
| Data migration errors | Dry-run importer with a row-level validation report; idempotent re-import |
| Adoption by managers | Teams bot and chat for the common asks; plain-language screens |
