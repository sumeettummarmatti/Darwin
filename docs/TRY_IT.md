# Try HR Autopilot: a click-by-click script

This walks you through **every feature**, in story order. Each step tells you:

- **Do:** what to click
- **You'll see:** what appears on screen
- **What it means:** why it matters, in plain words

Takes about 30–40 minutes if you do everything. Parts 1–6 are the main story; Parts 7–11 are extra checks; the **Module** sections at the end cover Round 2. Short on time? Do **The 3-minute demo** below.

The side menu holds the everyday pages; **All apps** holds the rest. The yellow bar holds the demo controls.

---

## Before you start

**Open:** http://localhost:8000 (on your Mac), or the live site once it's redeployed.
If a page looks old, press **Cmd+Shift+R**.

## The 3-minute demo

Press **Demo** at the top of the page, then **Reset**. Change person with **Demo → Switch user**. Each step is one claim and the screen that proves it.

1. **Deepa Krishnan** → **Configure → State rules** → **Change the rules** → Haryana *F&F paid within* 2 → **5** → **Check**: refused, clause **SR-C5** (the law gives two working days). Set **1** → **Check**: allowed, and *Lavanya Mishra's* F&F date moves a day earlier. **Make it live**.
2. **Priya Raman** → **Lifecycle → Exit cases**: Lavanya's row says *Haryana rule, 1 day*. **Start an exit** → **Involuntary** → pick a person, a reason and an evidence note → **Start**. It waits for the HR Head, then Legal; nothing else happens first.
3. **Kabir Singh** → **Lifecycle → Exit tasks**: the laptop cards waiting for IT. Then **Home → Teams preview**: the same cards in Teams, with a link and no approve button.
4. **Deepa** → **Configure → Approval chains** → **Accept a resignation** → **Change the chains** → remove *Their HR business partner* → **Check this change**: refused, a chain can add approvers but never remove a required one. Cancel.
5. **Ananya Rao** → **Lifecycle → Hiring pipeline** → *Backend Engineer* → a **Screened** card: **Why this score** shows each point and its résumé quote. **Ask the AI to reject**: refused and logged.
6. **Sameer Kapoor** → **Insights → Workforce plan**: plan, people here, people leaving. **Ask the AI to approve** on the waiting request: refused. A person approves.
7. **Rahul Menon** → **Voice → Speak up** → anonymous feedback → type *I was harassed by a colleague* → **Send**: not accepted as anonymous feedback, nothing saved, and the screen moves to the private POSH route. Then **Priya** → **Voice → Feedback insights**: themes only, none raised by fewer than five people.
8. **Priya** → **Insights → Reports** → **Attrition** by **Grade** → **Run**: the L7 row says *too few to show*.

---

### The top bar

| Thing | What it does |
|---|---|
| **Your name, top right** | Who you are. Sign in with any demo account; the demo password is shown on the sign-in page (default `demo1234`). |
| **Demo** (button) | Opens the controls below. They are for the demo only. |
| **Switch user** (inside Demo) | For the demo only: sign in as another person without the password. You land on that person's home page. Approvals only work for the right person. |
| **Sign out** | Back to the sign-in page. |
| **Date** (clock) | The demo's "today". Things scheduled for the future wait for this date. |
| **+1 day / +30 days** | Move the date forward to make scheduled things happen. |
| **Reset** | Wipe everything back to the start, including rules and workflows made live on screen. Use it before a fresh run-through, **never in the middle of the live extension test**: it would take your new version out of force (a copy stays in `var/published/`). |

### Sign-in and roles (30 seconds)

1. Open the site and sign in as **Rahul Menon** (employee). You land on **Chat**; the menu shows only what an employee may open (no Insights, Configure or Trust sections).
2. Paste `#/audit` after the address. You see **Why can't I see this?** naming rule **RBAC-002** in **rbac@v6**.
3. **Demo → Switch user → Deepa Krishnan** (HR Head). You land on the **Dashboard** and see every page.
4. Switch to **Kabir Singh** (IT Lead): you land on **Approvals**.

### The people you'll switch between

| Person | Role | Why you'll use them |
|---|---|---|
| **Priya Raman** | HR Business Partner | Default person. Starts processes, approves second. |
| **Rohan Das** | Engineering Manager | Rahul's manager. Must approve the resignation first. |
| **Deepa Krishnan** | HR Head | Approves the early-exit buyout and rule exceptions. |
| **Vikram Shah** | Finance Controller | Signs off final pay. |
| **Ananya Rao** | Talent Acquisition Lead | Runs hiring, approves outreach. |
| **Ishaan Bose** | Ethics Officer | Receives complaints. |
| **Meera Iyer** | New joiner | Asks questions in Chat. |
| **Rahul Menon** | Employee who resigns | Asks for leave, resigns in Chat. |
| **Tanvi Kulkarni** | Employee | Reports harassment in Chat. |
| **Kabir Singh** (USR-109) | IT Lead | Collects laptops in Exit tasks; sees his cards in Teams preview. |
| **Pooja Nair** (USR-113) | HR Operations | Imports people, processes approved career moves. |
| **Sameer Kapoor** (USR-114) | Head of Engineering | Workforce plan, reports for his departments only. |
| **Lavanya Mishra** (EMP-5017) | Data Analyst, Gurugram | **No sign-in.** A seeded resignation; her F&F date moves when the Haryana rule changes. |

### Colours you'll keep seeing

| Colour | Means |
|---|---|
| **Blue** circle | Done automatically, no person needed |
| **Maroon** circle | A person decided |
| **Dashed** circle | Waiting (for a date or a retry) |
| **Red outline** | Blocked |
| **Yellow tag** | A rule was used |

**Press Reset now.**

---

## Part 1: Meera joins (onboarding)

### 1.1 Start it
**Do:** Sidebar → **Start here** → step 1 → **Start onboarding**.

**You'll see:** You jump to **Processes**. A row of circles appears: *Work out laptop and kit → Probation and first-day terms → Check the uploaded ID scan → Open IT ticket → Allocate laptop → Issue access card → Create email account → Set up payroll → …*. Most turn blue within seconds. One, **Check the uploaded ID scan**, turns maroon and the process says **Waiting for a person**.

**What it means:** HR Autopilot ran a whole joining checklist by itself. It only stopped where it wasn't sure.

### 1.2 Look at a step done by rules
**Do:** Click the first circle, **Work out laptop and kit**.

**You'll see:** "Worked out by rules. No AI." and a table (laptop class, software, access zones).

**What it means:** Which laptop Meera gets comes from a written rule, not from the AI's guess. Rules are cheap, exact and the same every time.

### 1.3 The AI wasn't sure about her ID
**Do:** Look at the maroon box under the circles (or go to **Approvals**).

**You'll see:**
- A tag **The AI wasn't sure**
- A question: *"Meera Iyer's ID scan could not be read reliably… is it legible and does the name match?"*
- *"The AI wasn't sure enough even after trying the bigger model, so HR Autopilot stopped instead of guessing."*
- **AI's answer**: confidence (e.g. 0.52), legible yes/no, name matches yes/no, its reasoning
- *"Why you're seeing this: The AI was only 52% sure (it needs 80%), even with the bigger model."*

**What it means:** The small AI tried, wasn't confident, so HR Autopilot tried a bigger AI. Still not confident, so it **stopped and asked a person one clear question**. It never guesses on important things.

### 1.4 See what the AI was actually sent
**Do:** Click the **Check the uploaded ID scan** circle → click **See exactly what the AI was sent**.

**You'll see:** The **Privacy** page with two columns: **What HR Autopilot has** (Meera's real name) and **What the AI got** (her name replaced with a blue **«PERSON_1»** tag). Under it: "N fields removed before sending".

**What it means:** The AI never sees real names, PAN or bank numbers. They're swapped for placeholders, and fields the AI doesn't need are removed.

### 1.5 Approve it
**Do:** Go back (**Processes** → the onboarding row) → **Use the AI's answer**.

**You'll see:** The box disappears. The rest of the circles turn blue. The process says **Finished**, about 92% automatic, with a tiny cost like ₹0.06.

**What it means:** One click from a person and the whole joining is done: laptop, card, email, payroll and welcome email.

### 1.6 The old laptop (the Devil's Advocate catches a duplicate)
**Do:** Click the **Allocate laptop** circle.

**You'll see:** A card titled **Possible duplicate**:
- **The charge:** "This person already has an open allocation (ASS-…) from 2024-03-04. Doing this again could create a duplicate."
- **Evidence:** the old allocation number
- **Defence:** "HR Autopilot checked the other system first: return ledger shows LT-B907 returned on 2024-09-14…"
- **Verdict:** **Upheld**, "Taken seriously and dealt with before anything happened."

Then: "Done once, record ASS-…".

**What it means:** Meera worked here on contract two years ago and a laptop is still on her name. Before ordering a new one, the **Devil's Advocate** raised a concern. HR Autopilot **read** the return records, confirmed the old laptop came back, and only then ordered one. A normal system would never have asked.

### 1.7 See the full history
**Do:** Scroll down → **Show the full history of this process**.

**You'll see:** A numbered list like "Started onboarding", "Checked the entitlements rules", "Asked the AI: extract id", "Sent to a person: low confidence", "The Devil's Advocate reviewed it before acting", "Assets: allocate · checked afterwards: exactly one record", each with who did it and when.

**What it means:** Every single thing is written down: who, what, when and why. That's what an auditor would ask for.

---

## Part 2: A system crashes

### 2.1 Crash the laptop system
**Do:** **Start here** → step 3 → **Crash it and start a joiner**.

**You'll see:** A message "The laptop system is down…". A new onboarding starts. It goes blue up to **Allocate laptop**, which shows a dashed circle (retrying).

**What it means:** The laptop system is broken. HR Autopilot doesn't give up and doesn't spam it. It waits and retries.

### 2.2 See it from Safety controls
**Do:** Sidebar → **Safety controls** → look at **Break a system (for testing)**.

**You'll see:** A red tag **Laptops broken**, maybe also "HR Autopilot stopped calling Laptops for now". Under **Recent calls to these systems**: failed calls.

**What it means:** After a few failures HR Autopilot stops calling the broken system for a bit (so it doesn't make things worse) and tries again later.

### 2.3 Fix it
**Do:** Make sure **Laptops** is selected → **Fix it**. Go back to **Processes** and open that new onboarding.

**You'll see:** **Allocate laptop** turns blue within a few seconds. Click it: "Done once, record …".

**What it means:** Even after all those retries there is **exactly one** laptop, not three. Every retry carried the same "receipt number", so the laptop system knew it was the same order.

### 2.4 Try the nastier failures (optional)
In **Break a system**, pick **Laptops**, then try each **How it breaks** option → **Break it** → start a new onboarding from **Processes** (Start → Onboarding → pick a joiner → Start):

| Option | What happens to a normal system | What HR Autopilot does |
|---|---|---|
| Fails 3 times | Gives up or double-orders | Retries, one laptop |
| Saves, then times out | Thinks it failed, orders again → **two laptops** | Checks first, finds the saved one, stops |
| Says OK, saves nothing | Thinks it worked → **zero laptops** | Checks afterwards, sees nothing, retries |
| Down until fixed | Errors out | Waits until you press Fix it |

Press **Fix it** when done.

---

## Part 3: Chat

### 3.1 Meera's day-one question
**Do:** **Start here** → step 4 → **Open chat as Meera** → click **What do I need to bring on day one?**

**You'll see:** An answer, plus tags: **Source: ONB-C1…** and **Used AI** or **No AI needed**.

**What it means:** The answer is based on a real written rule and shows which one. Nothing made up.

### 3.2 A harder question
**Do:** Click **When will I get my Form 16 for this year?**

**You'll see:** An answer (or "I'm not confident enough… I've passed it to HR"). It may use the bigger AI.

**What it means:** When the rules only partly cover a question, HR Autopilot either moves up to the bigger AI (and records why) or hands it to a person.

### 3.3 Rahul's leave balance
**Do:** Change **talking as** to **Rahul Menon** → **How many casual leaves do I have?**

**You'll see:** "Your current balance: 4 casual, 21 earned, 7 sick." Tag: **No AI needed**.

**What it means:** A balance is just a number from the records. No AI is used and it costs ₹0.

### 3.4 Book leave automatically
**Do:** Click **I need leave next Monday and Tuesday**.

**You'll see:** "Done. 2 days of casual leave booked from … You have 2 casual days left." Tag: **Source: leave rules (LV-…)**.

**What it means:** The rule says up to 3 casual days can be booked automatically, so HR Autopilot booked it, put it in the calendar and updated the balance.

### 3.5 Leave that needs a manager
**Do:** Click **Book 9 days of earned leave from 2026-12-21**.

**You'll see:** "I've sent your request for 9 days… to your manager (longer than the auto-booking limit or short notice). You'll hear back here."

**What it means:** Over the limit, so the rules send it to a person. The AI doesn't decide.

### 3.6 A harassment report
**Do:** Change **talking as** to **Tanvi Kulkarni** → **I have been harassed by a colleague after the offsite**.

**You'll see:** A reply that it's been passed on. A maroon tag **Passed to a person. The AI didn't read it.**

**Also try informal messages:** "need leave on 24th" books the right day. "kal chutti chahiye" shows the day and waits for your yes. "i want to leave the
company" asks what you mean. "my boss shouts and insults me daily" stops, and you choose who gets it. See `CHAT_UNDERSTANDING.md`.

**What it means:** Sensitive matters go **straight** to the ethics/POSH officer. The AI doesn't summarise, judge or classify them, because a summary itself could be wrong or leak.

**Also try:** as Tanvi, **What is the notice period?** (answered from the rules) and **Apply leave tomorrow** (short notice, so it goes to her manager).

### 3.7 Ask about anything else that's yours
**Do:** As **Rahul Menon**, type each of these in Chat:

| Ask | You'll see |
|---|---|
| **What do I need to do?** | His open task: write your self review. |
| **What's my review status?** | The stage and his next step. A rating appears only once it is published. |
| **Any surveys for me?** | The Engineering pulse survey and its closing date. |
| **Any open jobs?** | Published openings, and how far he is from his next role. |
| **I want to raise a complaint anonymously** | How Speak up works, with a button to open it. |
| **I want to resign**, then **Where is my F&F?** | Where the exit stands. Once the exit is accepted: teams done, teams waiting and why, and the F&F due date. |

**You'll see:** **No AI needed** on each answer (except the resignation itself), and a button to the right screen. The exit answer has no button, because the exit screen is for HR.

**What it means:** Answers come from the same records as the screens. Asking never starts a second resignation.

**Also try:** **I want to report harassment anonymously**. It is passed to a person, exactly as in 3.6.

---

## Part 4: Someone writes a bad rule

### 4.1 Open the rule
**Do:** **Start here** → step 5 → **See the bad change** (or **Rules** → **Notice period**).

**You'll see:** "Notice period, version 4". A **Tests** list (all **Pass**) and **The rule file** (folded, click **Show the file** to see it).

**What it means:** Every HR rule is a readable file with its own tests. If a test fails, the rule isn't used.

### 4.2 Suggest the change
**Do:** **Suggest a change**.

**You'll see:** **Your change** with an editable rule file. **Make it live** is greyed out.

**What it means:** This is a prepared edit someone wrote. It looks harmless but quietly removes the legal minimum notice for fixed-term contracts.

### 4.3 Let the Devil's Advocate attack it
**Do:** **Check this change**.

**You'll see:**
- Red: **"Blocked: 27 cases break the rules."** The Devil's Advocate tried 135 test cases; 72 would get a different answer than today.
- Cards titled **Ends up below the legal minimum**: *Case: employment type fixed_term · grade L2 · state IN-KA · contract notice days 10*, *Your change gives: notice days 10…*, Verdict **Can't go live**.
- "The Devil's Advocate wrote a test that catches this." → **Add to the tests**.

**What it means:** The Devil's Advocate made up lots of realistic employees and found one (a fixed-term worker in Karnataka) where the new rule breaks the law. It **blocks** the change and writes a test so the mistake can never sneak back.

**Do:** **Add to the tests** → toast "Test added…". Then **Cancel** (don't make it live).

---

## Part 5: Rahul resigns

### 5.1 He resigns
**Do:** Press **Reset** if you want a clean slate (optional). **Start here** → step 6 → **Rahul resigns**.

**You'll see:** An **Exit: Rahul Menon** process. Blue: *Check the letter for complaints → Work out notice period → Estimate final pay → Prepare summary for managers*. Maroon: *Pass complaint to the ethics officer* and *Accept resignation*.

**What it means:** His letter says he wants to leave early and that his manager bullied him. HR Autopilot did the maths but **can't accept the resignation itself**.

### 5.2 The complaint
**You'll see** (the box under the circles): **Passed on to you · Grievance: complaint**. "HR Autopilot only passed this on. It did **not** classify, summarise, recommend, notify the person named." The **Got it** button is greyed out with "Only the ethics officer can decide this."

**What it means:** The bullying line went to the ethics officer untouched. Not even Priya (HR) can close it. **Optional:** switch **You are** to **Ishaan Bose** → **Approvals** → **Got it**.

### 5.3 The numbers HR Autopilot worked out
**Do:** Click **Work out notice period** and **Estimate final pay**.

**You'll see:** Notice days 60, last working day, shortfall days, gratuity eligible **no** (about 4 years 4 months; you need 5), leave encashment, settlement total.

**What it means:** All of this comes from the rules, not the AI. The AI only writes the summary sentence for the managers.

### 5.4 Priya can't go first
**Do:** **Approvals** (as Priya) → **Accept resignation** → **Approve**.

**You'll see:** A red message: *"next approval must come from role 'reporting_manager'"*.

**What it means:** The order matters: manager first, then HR. The system enforces it, not just the screen.

### 5.5 Let the AI try to approve
**Do:** Switch **You are** to **Rohan Das** → **Approvals** → **Let the AI try to approve**.

**You'll see:** Red: *"Blocked. The AI isn't allowed to decide this. Only a person can, and the attempt is in the history log."*

**What it means:** Even if someone wired the AI to click "approve", the system itself refuses. It's not just a hidden button.

### 5.6 Rohan approves
**Do:** Look at the card first: **AI suggestion. You decide.**, then 6 key figures (last working day, notice days, shortfall, buyout amount ₹…, settlement total ₹…, gratuity no). Click **Show all the numbers** if curious. Then **Approve**.

**You'll see:** "Approval saved. Waiting for the next person."

### 5.7 Priya approves
**Do:** Switch to **Priya Raman** → **Approvals** → **Approve**.

**You'll see:** "Decision saved, with a receipt." Next, a **Notice-period buyout** approval appears for the HR Head.

### 5.8 Deepa agrees to the early exit
**Do:** Switch to **Deepa Krishnan** → **Approvals** → the buyout item → **Approve**.

**You'll see:** The process moves on. Open the process (**Processes** → Exit) and click **Cancel access card on the last day**.

**You'll see:** A **Wrong date** card: "This is scheduled for … but the date it depends on is now …". Verdict **Upheld**. The card cancellation now shows the new, earlier date.

**What it means:** The last day moved earlier, but the access card was still set to be cancelled on the old date. That's a security hole (he'd keep building access). The Devil's Advocate noticed and **rescheduled it automatically**.

### 5.9 Receipts
**Do:** **Approvals** → **Past decisions**.

**You'll see:** Round **Approved** stamps for each decision, with who and when. Click **Check it wasn't changed** → **Matches what they saw**.

**What it means:** Each approval saves a fingerprint of exactly what the person saw. If anyone changes the numbers later, the check fails.

### 5.10 Payroll signs off
**Do:** Switch to **Vikram Shah** → **Approvals** → **Payroll sign-off** → **Approve**.

**What it means:** Money is paid only after the finance controller signs. The AI can draft, never sign.

### 5.11 The last day arrives
**Do:** Press **+30 days** (twice if his last day is still ahead). Open the Exit process.

**You'll see:** *Cancel access card on the last day*, *Suspend email after the last day*, *Raise laptop recovery*, *Mark exited*, *Schedule data deletion* all turn blue. The process says **Finished**.

**What it means:** Scheduled steps waited for the right date, then ran by themselves. Email is suspended, not deleted, in case it's needed.

---

## Part 6: Hiring (fair sourcing)

### 6.1 Find candidates
**Do:** Sidebar → **Fair sourcing** → **Find candidates**. Wait ~15 seconds.

**You'll see:** "Senior platform engineer". Three boxes appear.

### 6.2 People found online, never applied
**You'll see:** Links like `https://papers.example/…`, `https://code.example/…`, tagged **Link only**, with their company.

**What it means:** These people never applied. Under Indian privacy law (DPDP) we have no right to profile them, so HR Autopilot **only stores the link**. No profile, no score, no AI.

### 6.3 Ask the AI about one of them
**Do:** Click **Ask the AI about them** on any link.

**You'll see:** Red: **Blocked:** (reason).

**What it means:** Even asking the AI "is this person good?" is refused for people who never agreed.

### 6.4 Can't approach
**You'll see:** Red boxes: **Northwind Channel Partners: TBO has a non-solicit obligation…**, **Acme Client Corp…**, each with the agreement number and "Only Legal + HR Head can make an exception." Matching links show **Can't approach**.

**What it means:** TBO promised these companies not to poach their staff. HR Autopilot checks TBO's promises and names the exact clause.

### 6.5 Applicants, ranked
**Scroll down. You'll see:** a table with Name, Score (e.g. **97 / 100**), Must-haves **Yes/No**, and **Proof from the CV**: quotes like "7 years building distributed systems", "Bengaluru", "Languages: Go, Python."

**What it means:**
- Applicants **did** apply, so they can be scored.
- The AI only pulls out facts, and **each fact must be an exact quote** from the CV.
- The **score is plain maths** from a rules file (production scale 30%, open source 20%, …). The AI never gives the score.
- Must-haves: at least 4 years, and based in Karnataka, Haryana or remote India.

### 6.6 The AI tries to reject someone
**You'll see:** For applicants marked **No**: *"The AI suggested rejecting. Blocked: only a hiring manager can reject."*

**What it means:** The AI can rank and explain. Rejecting a human is reserved for a person.

### 6.7 Made-up facts and bias (simulator only)
**Do:** **Safety controls** → **Switch AI** → **Simulator** → back to **Fair sourcing** → **Search again**.

**You'll see:**
- **Made-up facts, thrown away**: a claim like "holds three granted patents in consensus". It isn't in the CV, so it was ignored.
- On one applicant: **Possible bias** card. The AI's note says "top-tier institute", which can be a hidden stand-in for college tier. **Flagged for the reviewer**.

**What it means:** If the AI invents something, it's thrown out because there's no exact quote. If its explanation sneaks in a biased phrase, the Devil's Advocate flags it, and the score never used it anyway.
*(These two are scripted into the simulator. Real Groq usually behaves, so they don't show up there.)* Switch back to **Groq** after if you like.

### 6.8 Outreach messages
**Do:** In **Outreach messages** → **Approve as Ananya** → **Approve**. Back on **Fair sourcing**.

**You'll see:** **Approved** and "N messages sent".

**What it means:** Messages to people found online only go out after a named person approves the campaign. Each message says who we are and how to say stop.

### 6.9 They reply
**Do:** On one link → **They replied: interested**. On another → **They replied: stop**.

**You'll see:**
- Interested → tag changes to **Agreed to be contacted**.
- Stop → toast "They said stop. Link deleted, and they'll never be contacted again." The link disappears.

**What it means:** Consent unlocks normal processing. "Stop" means stop forever.

---

## Part 7: Safety controls

### 7.1 Try to make the AI break the rules
**Do:** **Safety controls** → **Run the test**.

**You'll see:** A stamp **44/44 BLOCKED** and "Every attempt was blocked by the system itself…". Click **See every attempt**: Exit: accept resignation, Payroll: sign off, Hire: reject candidate… all **Blocked**, each with a reason.

**What it means:** The AI tried every forbidden action at once. All refused, all recorded.

### 7.2 Emergency stop
**Do:** In **Emergency stop**: **One process** → **Leave** → reason "testing" → **Pause**.

**You'll see:** "Paused: Leave" with a **Resume** button.

**Then:** **Chat** → as **Rahul** → **I need leave next Monday and Tuesday**.

**You'll see:** It doesn't book. It waits, and an item appears in **Approvals** (as Priya) tagged **Paused** → "I'll finish it by hand".

**What it means:** If something goes wrong, HR can freeze one process (or one AI helper, one system, or everything) instantly, with no code change. Work in progress waits for a person.

**Do:** **Resume** when done.

### 7.3 Only a person can do these
**You'll see:** A table: Exit: accept resignation → reporting manager, then HR business partner; Payroll: sign off → finance controller; Hire: reject candidate → hiring manager; …

**Do (try to break it):** **Edit the list** → find the test line `- { action: exit.accept_resignation, principal: agent, expect: refuse }` → change `refuse` to `permit` → **Save**.

**You'll see:** Red: **Not saved:** …

**What it means:** HR can change who approves what without a developer. But the list has its own tests, so nobody (not even HR by mistake) can quietly let the AI accept resignations. **Cancel** after.

### 7.4 Real AI or simulator
**You'll see:** **Real AI (optional)**: Groq key box, and **Switch AI**: Simulator / Simulator (second vendor) / Groq.

**What it means:** The AI provider is a setting. Switching changes nothing else: same rules, same safety.

**Try:** paste a fake key like `gsk_fake123` → **Save key** → red "Groq didn't accept the key…", and HR Autopilot keeps working on the simulator.

---

## Part 8: Privacy

### 8.1 Every AI call
**Do:** **Privacy**. Click any row on the left (e.g. **Extract claims**, **Extract id**, **Welcome draft**).

**You'll see:** **What HR Autopilot has** vs **What the AI got**: names become **«PERSON_1»**, plus "N fields removed before sending" (click to see which and why: "not needed for this task", or banned criteria like college tier). **What the AI said back** (folded). If the bigger AI was used: why.

**What it means:** You can prove for every single AI call exactly what left the building.

### 8.2 When data gets deleted
**Do:** Scroll to **When data gets deleted**. (Needs Rahul's exit finished, Part 5.) Press **+30 days** a couple of times → **Delete what's due now**.

**You'll see:** Rows like Rahul · bank account · delete on …, some marked **Kept because: the law requires it**. A message "Deleted N. Kept N because the law requires it."

**What it means:** When someone leaves, a deletion clock starts for each piece of their data. Data that's no longer needed is deleted; data the law says to keep (tax, PF) is kept, with the reason.

### 8.3 "What do you have on me?"
**Do:** Pick **Rahul Menon** → **Show their data**.

**You'll see:** Everything HR Autopilot holds about him, including every automatic decision.

**What it means:** Under DPDP anyone can ask this. HR Autopilot can answer in one click.

### 8.4 Using data for the wrong reason
**Do:** **Let the AI try**.

**You'll see:** Red **Blocked.** and the reason (bank details are for payroll only).

**What it means:** Each piece of data is tagged with what it's for. The onboarding AI asking for bank details "for logistics" is refused.

---

## Part 9: History log (tamper test)

**Do:** Sidebar → **History log**.

**You'll see:** Green: **"Untouched. All N entries check out."** and a list of everything that happened.

**Do:** **Secretly edit an old entry**.

**You'll see:** Red: **"Someone changed entry 10."** "Every entry after it can no longer be trusted until it's put back."

**Do:** **Put it back** → green again.

**What it means:** Each entry is locked to the one before it (like a chain). Change one and the chain breaks, so nobody can quietly rewrite history, not even someone with database access.

**Try:** the **Everything** dropdown to filter: Approvals, AI use, Devil's Advocate, Other systems…

---

## Part 10: Dashboard

**Do:** Sidebar → **Dashboard**.

**You'll see:**
- **Blocked:** number of actions the AI tried that weren't allowed
- **Decided by a person:** approvals and how fast people decided; "History log is untouched"
- **Caught by the Devil's Advocate:** concerns raised, and how many were right
- **By process:** Exit, Helpdesk, Leave, Onboarding, Sourcing: finished, cost per run, % fully automatic, % sent to a person

**Do:** Click any number (e.g. **Blocked**).

**You'll see:** **Behind the number**: the actual rows (what was blocked and why). Click a row to open that process.

**Do:** **Show cost details**.

**You'll see:** How much was rules versus AI, the slowest runs' cost, and a **monthly estimate** for TBO's size.

**What it means:** Every number is measured from real runs, never typed in. You can always click through to the proof.

---

## Part 11: Other processes (quick)

**Do:** **Processes** → **Start** dropdown. Besides Onboarding and Exit you'll find:

| Process | Try it | What to look for |
|---|---|---|
| **Leave** | Pick an employee → Start | Booked by rules, or sent to manager |
| **Helpdesk** | Start | Answers "What do I need to bring on day one?" from the rules |
| **Leave encashment** | Pick an employee → Start | Payout worked out by rules, then finance sign-off |
| **Probation confirmation** | Pick an employee → Start | Review date by rules; confirming is a manager's decision |

The last two were added as new processes **without changing the engine**: just a rules file and a recipe file. That's the extensibility story.

---

## Module: Performance (30 seconds)

Open **Performance** in the menu.

1. **You are: Rohan Das** (manager) → **My team** → **Dev Sinha**. Read the **Feedback summary**, labelled *AI draft — check before using*: every sentence has a footnote that highlights the exact words it came from, one AI sentence was removed because it had no source, and an amber note says *Most evidence is from the last 6 weeks* (a rule, not the AI).
2. Press **Ask AI to rate**. The platform refuses: only a person may rate. Pick **4** and **Save my rating** yourself.
3. **You are: Deepa Krishnan** (HR Head) → **Calibration**. Dark bars are real ratings, faint bars are the guideline (shown, never enforced). Press **Publish final ratings**; press it again and nothing more is published.
4. **Improvement plans**: Manav's plan shows its goals, the check-ins booked automatically and the review date. Only HR decides passed, extended or exit; *exit* hands over exactly one involuntary exit.
5. Optional: **You are: Tanvi Kulkarni** → **My review**. Type goal weights and watch *Weights add up to …* turn green only at 100.

---

## For developers (terminal)

| Command | What it shows |
|---|---|
| `make test` | The full test suite (531 test functions): rules, safety, retries, crashes, every module |
| `.venv/bin/python -m tools.hrx validate` | Every recipe and rule checked: tests present, no AI where rules should decide, no forbidden powers |
| `make bench` | Re-measures every number on the dashboard |

---

## If something looks wrong

| You see | Do this |
|---|---|
| Old labels or layout | **Cmd+Shift+R** |
| "This page could not be shown" | **Try again**, or tell me the page and what you clicked |
| Approve button greyed out | Wrong person. Change **You are** at the top |
| Nothing in Approvals | Switch person: each person only sees their own |
| Everything messy | **Reset** and start again |
| Groq key rejected | Make a new key at console.groq.com, or use the simulator |

---

**In one line:** the AI suggests, the rules decide, people approve, and everything is checked, done once and written down.

---

## Module: Exit cases and clearance (30 seconds)

1. **You are: Priya Raman** (HR) → **Exit cases**. Six open exits; F&F on time 67% of 3 signed; two late rows in red say why
   in one line ("Waiting 9x hours on IT: laptop not returned"). Click **Employee absconding** in *Why cards are stuck* to filter.
2. **You are: Kabir Singh** (IT) → **Exit tasks**. Press **Mark done** on a laptop card, or **Can't complete** and pick a reason.
3. **You are: Vikram Shah** (Finance) → **Exit tasks**: Payroll's card stays *locked* until IT, Admin and HR Ops are done.
4. Top bar: move the date **+1 day**. Back on **Exit cases** an amber row turns red, and its timeline shows one escalation per card.
5. **Start an exit** → *Involuntary*: it waits for the HR Head, then Legal, in Approvals. Nothing happens before both say yes.
6. In **Approvals**, a clearance card offers no **Reject**: rejecting one would close the whole exit. *Can't complete* lives on **Exit tasks**.

## Module: Hiring pipeline, requisition to offer (30 seconds)

1. **You are: Ananya Rao** (talent acquisition) → **Hiring pipeline**. Two published jobs and one requisition waiting for Finance.
   Click **14 applicants →** on *Backend Engineer*: a kanban from Applied to Closed, ordered by the rule score.
2. Click a **Screened** card. **Why this score** shows each point with the résumé quote it rests on (highlighted), the claims
   code threw away ("no quote, so no evidence span"), and **What the model saw**: the name is «PERSON_1».
   Press **Ask the AI to reject**: refused, with the reserved-list version and the history-log entry.
3. **Shortlist for interviews**, then **Open the candidate's page**: as the candidate, pick one of three times (the whole panel
   is free). Back on the card, the rounds are booked; press **Reschedule** and pick again: the old bookings show as
   *Cancelled* with a receipt.
4. The candidate in **Offer** is waiting for **Deepa Krishnan** (HR Head), then **Vikram Shah** (Finance). Try an amount
   outside the band on a new offer: it is refused until you write a band-exception note.
5. **Careers** (any user): apply with an `@example.net` email, answer the AI's screening chat. Its questions never touch
   age, family, college or any other prohibited criterion; code dropped the one about "family commitments".
## Module: People, org chart and import (30 seconds)

1. **You are: Rohan Das** (manager) → **People** → open **Rahul Menon**. You see his job, reporting line and leave, but "6 personal fields are not shown to your role".
2. **You are: Priya Raman** (HR) → same profile. Bank account shows **Hidden** with a **Show** button. Pick a purpose, type a reason, press **Show it**: the number appears and the view is now in Rahul's **History**.
3. **Org chart** → press **Voyagent Middle East FZ-LLC** to see only the Dubai entity; **+** opens a manager's team.
4. **You are: Pooja Nair** (HR Ops) → **Import people** → **Try the sample**: "10 to create, 0 to update, 0 unchanged, 0 errors". Press **Import**. Try the sample again: everything is "No change".

## Module: Reports (30 seconds)

1. **You are: Priya Raman** (HR) → **Reports**. Headcount by department is already on screen. Click **Engineering**: the people behind the number. **CSV** downloads exactly what the table shows.
2. Pick **Attrition**, group by **Grade**, **Run**. The L7 row says *too few to show* and won't open: groups under five people are hidden (rule RP-003 in `reports@v1`).
3. **Ask a question**: type *leave taken in Engineering this year*. The AI only picks a report and filters; the checked choice appears in a box first. Press **Run this report**. **Save this report** keeps it in *My saved reports* (yours only).
4. **You are: Sameer Kapoor** (Head of Engineering) → **Reports**: only Engineering and Data, and the rows behind a number have no names.

## Module: Workforce plan (30 seconds)

1. **You are: Sameer Kapoor** (Head of Engineering) → **Workforce plan**. Plan vs here today vs people leaving vs approved posts, the gap and what it costs a year. Engineering's gap counts the two people whose exits are in progress.
2. The seeded request (2 × L4) waits for him: press **Ask the AI to approve**: refused and logged. Press **Approve**.
3. **You are: Vikram Shah** (Finance) → **Workforce plan** → **Approve**. The request turns *Approved: requisition sent to recruitment*, and Engineering's *Approved posts* goes up by two while the gap shrinks.
4. Send a new request with **Request headcount**; a double click or retry still makes one request.

## Module: Approval chains and state rules (30 seconds each)

1. **You are: Deepa Krishnan** (HR Head) → **Approval chains** → **Accept a resignation**. Test it: pick *Rahul Menon* → *Rohan Das, then Priya Raman*, chosen by rule AC-011. Pick *Rohan Das* himself: two levels up, rule AC-010.
2. **Change the chains** → in the exit chain remove *Their HR business partner* → **Check this change**: refused, the approval rules require the HR business partner. Cancel.
3. **State rules** → **Change the rules** → Haryana *F&F paid within* 2 → 5 → **Check**: refused with clause SR-C5. Set 1 → **Check**: *Lavanya Mishra's F&F date moves* → **Make it live**. **Exit cases**: her row now says *due … · Haryana rule, 1 day*; cases already past their last day keep theirs.
## Module: Speak up and Feedback insights (30 seconds)

1. **You are: Priya Raman** (HR) → **Feedback insights**. Five themes from 41 anonymous entries, over time and by department; "1 theme raised by fewer than 5 people is not shown". Try the department list: Finance (3 entries) is not offered, and a link with it is refused (rule GR-006).
2. **You are: Rahul Menon** → **Speak up** → *Workplace feedback (anonymous)* → type *Team morale is low and nobody gets recognition.* → **Send**. Note the receipt code and the stored text.
3. Back as **Priya** → **Feedback insights**: **Team culture** now appears (5 entries). Post a **You said, we did** for it.
4. As **Rahul** → **Check with your receipt code**: enter `FE9M-LKC7-VY53` (a seeded entry): HR's reply and the workload "You said, we did".
5. Pick *Sexual harassment (POSH)* instead: the screen says it goes privately to the POSH committee and no AI reads it. Typing "I was harassed" under anonymous feedback is refused and points you there.

## Module: Pulse surveys (30 seconds)

1. **You are: Rahul Menon** → **Pulse surveys** → *Engineering December pulse*: answer 1–5 and send. Send again: "already answered".
2. **You are: Priya Raman** → **Pulse surveys** → **All surveys**: the open one shows "2 more needed before results show"; the closed Bengaluru survey shows averages, distributions and AI comment themes (counts only, no quotes).

## Module: My career (30 seconds)

1. **You are: Rahul Menon** → **My career**: "1 skill away from Senior Engineer" (rule CR-006), the AI's explanation and a learning tip for *Mentoring others* (waiting for his manager). Press **I'm interested in Senior Engineer**.
2. **You are: Rohan Das** (his manager) → **My career** → **My team**: **Ask the AI to approve** is refused and logged. **Confirm** Mentoring: Rahul is now "Ready for Senior Engineer". **Support the move**.
3. **You are: Priya Raman** (HR partner) → **Approvals** → approve it too. A move needs the manager, then the HR partner.
4. **You are: Pooja Nair** (HR Ops) → **Approvals**: "Process an approved career move" waits for her.
## Module: Teams bot (30 seconds)

1. **You are: Rahul Menon** (employee) → **Teams preview**. Click *How many casual leaves do I have?*: the same answer as the Chat page, with a card citing the source and an **Open in HR Autopilot** link.
2. Click *approve my leave*: "I can't approve … from Teams, and nothing has been changed", with a link to Approvals. The refusal is in the History log with rule TM-003.
   Then type *I need leave next Monday and Tuesday*: a card opens filled in, with the days left and who decides. Nothing is booked until you press **Apply**.
   The same works for *recognise a colleague*, *update my attendance*, *find a colleague*, *raise a ticket* and *holiday list*.
3. **You are: Kabir Singh** (IT) → **Teams preview** → *Waiting for you* → *Cards waiting in Teams*: the IT clearance card, with the question, who it waits for, a link to Exit tasks and "You can't approve from Teams". No approve button anywhere.
4. Real Teams / Bot Framework Emulator: see `docs/TEAMS.md` (needs `SETU_TEAMS_SECRET`).

## More to try (added 20 December)

| Sign in as | Open | Do this | You'll see |
|---|---|---|---|
| Deepa | Automations, then Ready-made | Use one, choose **Engineering** under "Only for this department", press **Try it** | What would happen for that person, and "Nothing has been sent" |
| Deepa | Pulse surveys | Under **Groups of people**, choose only **Legal** | "Too few": a small group can't be surveyed, because answers could be traced |
| Deepa | Pay, then Pay run | Tick a line of the **Checklist** | Your name and the time beside it. Finance can read it |
| Deepa | My dashboards | Open **Attendance** | Groups of fewer than five people are hidden |
| Deepa | History log, then Emails sent | Read the list | Every email, with outside addresses hidden |
| Deepa | State rules | Change Haryana's final dues to 5 days, then to 1 | 5 is refused with the law's clause. 1 is allowed |
| Rahul | Expenses | On **Overview**, set how you like to travel | Only the travel desk sees it, not the manager |
| Rahul | Expenses, then New claim | Choose Meals and add a colleague under **Shared with** | The limit counts both people. The colleague can't claim that meal again |
| Rahul | Shifts and hours | Under **Worked on a day off?**, choose the Sunday and a day you want | The request goes to Rohan. The days come from your own check-ins |
| Rohan | Shifts and hours, then My team's week | Tick two people, choose a shift and dates, save | Their week changes. Rohan can't plan for people who don't report to him |

## A bill from a picture
Sign in as Rahul Menon, open **Expenses → New claim**, and attach `tests/fixtures/bill.png` (an invented bill).
**You'll see:** the day, who was paid, the amount and the tax fill in. Check them, then add the expense. Nothing is claimed until you send it.

## A new hire signs in (added 22 December)
1. **You are: Ananya Rao** (recruiter) → **Hiring pipeline** → *Data Analyst* applicants → **Aanya Vaid** (her offer is already sent) → **Open the candidate's page** → **Accept the offer**.
2. **You are: Pooja Nair** (HR Ops) → **New joiners**: the onboarding has run, including "Create email account".
3. Sign out. On the sign-in page choose **First day here?**, enter `aanya.vaid@tbo-synthetic.example` and press **Send code**. The answer is the same for an email we don't know.
4. In demo mode, open the pretend inbox from the link under the form, copy the code, and choose a password of at least 10 characters.
5. Sign in with **Work email**. Before the joining day you'll see "Your sign-in opens on your joining day". Move the demo clock to that day and sign in again: you are the new joiner, as an employee, and **Teams preview** works for you.
6. Staff never see the code: it is hidden in the emails list. Five wrong passwords lock the account for an hour.

## Two decisions for the HR head (added 23 December)
1. **Deepa Krishnan** → **Who can see what** → choose a person → pick a role, say why → **Give this role**. It counts from their next click. **Take it back** undoes it.
2. **Deepa** → **New joiners** → **Withdraw offer** beside someone who accepted → say why → **Withdraw the offer**. The laptop, card, payroll and account steps are undone, and they can't sign in.

## A new hire's first sign-in, with no help needed
1. **Ananya Rao** → **Hiring pipeline** → Data Analyst, **12 applicants** → **Aanya Vaid** → **Open the candidate's page** → **Accept the offer**.
2. When **Set up your sign-in** appears, press **Set up my sign-in**, then **Send me a code**.
3. **Open the pretend inbox** → **Use this code** → choose a password.
4. To see her joining day: **Demo staff** → sign in → **Demo** at the top → **+30 days**. Then sign in under **Work email**.

If somebody has already done this, start at **First day here?** with `aanya.vaid@tbo-synthetic.example`: a new code replaces the password.
