# Demo script: five-minute video and finale run sheet

Everything runs from the console (`make up`, open http://localhost:8000). Before recording: **Demo** at the top of the page, then **Reset**.
Change person with **Demo → Switch user**. **Start here** (All apps) also plays the older story beats in order.

## Five-minute video

| Time | Person and screen | Show | Say (short) |
|---|---|---|---|
| 0:00 | Rahul, Home | What waits for him; open **All apps** for three seconds, then leave it | "Everything an employee needs is here. What matters is what happens behind each button." |
| 0:25 | Start here → Meera's onboarding → the run | The old laptop is found before a new one is ordered; her faint ID scan stops for a person | "Rules decide. When the AI is unsure it stops and asks one question." |
| 1:20 | Rahul's exit → the run; then Safety controls → Run the test | Three team clearances, the settlement by state rule, the AI refused, a person's receipt | "The AI prepares. It cannot accept a resignation. The refusal and the decision are both on record." |
| 2:30 | Deepa, State rules → Change the rules → Haryana *F&F paid within* 2 to 5 → Check | Refused, with clause SR-C5 | "HR changes rules on a screen, without a developer, and cannot go below the law." |
| 3:10 | Ananya, Hiring pipeline → Backend Engineer → a Screened card | Why this score, with quotes from the résumé | "The AI reads. A rule scores. A person decides." |
| 3:50 | Deepa, My dashboards → Hiring; then Reports → ask a question | A ready-made dashboard, then a plain question answered | "Reports without waiting for the vendor." |
| 4:20 | Deepa, Dashboard → cost per run → its history entry | The rupee figure opened down to its log entry | "Every figure can be opened." |
| 4:45 | | | "Now give us your requirement." |

**Keep for questions:** Who can see what; a person's job on a past day (People → History); keys for outside systems; the pay dashboard (say the tax is
illustrative); files on tickets; Teams preview (say it is not connected to a real tenant); Together, Awards and Pip.

## Finale run sheet

1. **Demo → Reset**, then switch to Priya.
2. Story beats 1–9 as above, switching users from **Demo**: Rohan (USR-111) and Priya for acceptance, Deepa (USR-103) for the buyout, Vikram (USR-104) for payroll sign-off, Ishaan (USR-107) for the route-only acknowledgement, Ananya (USR-110) for the campaign.
3. **Demo → +30 days** (twice if needed) to pass Rahul's last working day: card revoked at 18:00, email suspended, retention clocks started. Personal data → retention table.
4. Audit chain → edit a row → verification breaks → restore.
5. Safety controls → Switch AI → *Simulator (second vendor)*; run `make test` in a terminal — still green.
6. **Live extension test:** `./hrx scaffold workflow <their-requirement>` → write the pack rules and tests → `./hrx validate` (expect the governance lint to catch something) → `./hrx test --workflow <name>` → start a run in the console. Rehearsed on leave encashment; see `docs/DEVGUIDE.md`.

## Scripted behaviours of the simulated provider (say so if asked)

The `sim` profile is deterministic. To exercise the defences on demand it is scripted to:

- give an imprecise gratuity explanation ("about four years and 240 days") in the exit packet, so the rule's number visibly wins;
- invent a patent claim for CAND-2004 whose quote is not in the résumé, so the span check discards it;
- write "top-tier institute" into CAND-2002's rationale, so gate D flags a college-tier proxy;
- return low confidence for Meera's faint ID scan (scan quality 0.42) at tiers 1 and 2;
- never raise Devil's Advocate objections of its own, which is why the fault corpus reports no model-only catches.

With a real provider, the kernel's behaviour is the same: the model's text never changes a computed value, and a claim without a span never reaches the scorer.

## Prepared answers

- *Does everything go through your kernel?* Pay, leave, expenses, exits, letters and succession do. Tickets, the feed and saved reports write their own tables, with a history entry. No AI can write either way.
- *Is the cost real or simulated?* Both are published. On Groq an exit cost ₹0.0141 and onboarding ₹0.0397 (exit v2). Newer lines are measured on the simulator. Monthly volumes are assumptions.
- *Why does `core/` have commits if you claim no kernel changes?* FairHire and the two rehearsals changed none. Round 2 did, for the org model and approval chains; the suite needed two bug fixes. The README lists every one with its reason.
- *What about the new Labour Codes?* Fixed-term staff get gratuity after one year (`settlement@v5`). Final dues are paid within two days (`state_rules@v2`). The wider meaning of wages is marked for counsel.

- *Can an agent accept a resignation?* The drill. Then the load-time check: a workflow granting `accept` to an agent cannot be deployed.
- *What personal data reached the model?* Privacy page: the exact outbound payload next to what the kernel held.
- *Is this cost real?* `make bench`, and every rupee drills to its audit entry. On the simulated provider the rate card is declared, not invoiced, and we say so.
- *What if we change provider?* `sim_alt` swap, suite green. `openai_compatible` is a config block.
- *What if the policy is wrong?* Pack tests, compliance CI, gate B, and the version in every audit entry.
- *How do we know Devil's Advocate is worth it?* We measured it. Rules catch 88% of planted defects with no false alarms. The model layer added nothing, on the simulator or on real Groq models, so we cut it to a measured trigger. No normal run in our bench fires it, so there it costs nothing.
