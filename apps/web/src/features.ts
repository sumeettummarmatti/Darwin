// What each page is for, in plain words. The home screen and the search box both read this list,
// so a page is described once. Access is decided elsewhere (App.tsx and the server), never here.
export type Feature = { about: string; words: string };

export const FEATURES: Record<string, Feature> = {
  story: { about: "A short tour of what HR Autopilot does", words: "help guide tour begin demo" },
  overview: { about: "What ran, what was blocked and what it cost", words: "numbers cost savings metrics" },
  inbox: { about: "Decisions waiting for you", words: "approve reject pending requests tasks sign off" },
  attendance: { about: "Check in, see your month and fix a missed day", words: "attendance clock punch shift overtime late holiday team hours" },
  leave: { about: "Your balances, booking days off and who is away", words: "leave holiday vacation sick casual earned time off day days off half day balance cancel" },
  expenses: { about: "Claim what you spent, ask to travel, attach receipts", words: "expense claim reimbursement receipt bill taxi cab trip travel flight hotel advance per diem mileage" },
  interviews: { about: "Interviews you run, and the feedback you owe", words: "interview panel candidate feedback interviewer schedule" },
  automations: { about: "When something happens, do the next thing by itself", words: "automation trigger api key access token outside studio no code connector integration systems if then rule" },
  dashboards: { about: "Your own charts on one page, shared or sent every week", words: "dashboard charts schedule scheduled report weekly monthly email analytics kpi" },
  handbook: { about: "Read and sign company policies", words: "handbook policy sign read acknowledge code of conduct posh data protection joining documents" },
  pay: { about: "Your payslips, your tax choice and the monthly pay run", words: "tax proof investment rent receipt insurance bonus loan arrears advance payslip salary payroll tax declaration regime pf provident fund take home ctc pay run" },
  "pay-review": { about: "Propose raises for your team inside a budget", words: "compensation salary review raise increment merit budget appraisal hike" },
  journeys: { about: "Guided plans for a new role, a new team or a new child", words: "journey milestone onboarding promotion parent baby pregnant child adoption maternity paternity plan tasks return first time manager" },
  joiners: { about: "Get ready for day one, or start onboarding for many people", words: "onboarding new joiner hire preboarding first day welcome bulk laptop" },
  together: { about: "Company news, polls, events, and thanking a colleague", words: "feed post recognition recognise appreciate award kudos thanks poll event news social announcement" },
  "one-to-ones": { about: "Meet your manager, keep notes, and plan what to learn", words: "one on one 1:1 meeting talk manager agenda feedback development plan goal learn" },
  "talent-review": { about: "Your team by results and room to grow", words: "talent grid nine box 9 box potential review calibration high performer" },
  succession: { about: "Who could take over each leading role", words: "successor talent pipeline key role backup replace ready leader" },
  letters: { about: "Proof of employment, salary or address, ready to print", words: "letter document certificate visa bank loan proof embassy verification address" },
  tickets: { about: "Ask a team for help and follow the answer", words: "ticket helpdesk support issue problem laptop access it admin raise" },
  chat: { about: "Ask HR anything, or book leave", words: "leave holiday balance question assistant resign helpdesk" },
  "teams-preview": { about: "The same assistant inside Microsoft Teams", words: "microsoft teams message card" },
  "hiring-pipeline": { about: "From a hiring request to an accepted offer", words: "recruitment candidate interview offer requisition applicant" },
  talent: { about: "Reach people who never applied, fairly", words: "sourcing candidates outreach consent" },
  careers: { about: "Open jobs, how to apply, and referring a friend", words: "job vacancy apply resume cv refer referral friend" },
  people: { about: "Find a colleague and see their record", words: "employee directory profile phone bank pan" },
  "org-chart": { about: "Who reports to whom", words: "manager team structure hierarchy" },
  performance: { about: "Goals, reviews and improvement plans", words: "360 feedback colleagues peers goal progress target activity cascade okr kpi goal rating review feedback appraisal pip calibration" },
  career: { about: "Your next role and the skills it needs", words: "promotion growth skill learning move" },
  "exit-cases": { about: "Everyone who is leaving, and what is holding them up", words: "resignation termination settlement fnf f&f notice relieving" },
  "exit-tasks": { about: "Your team's part in each exit", words: "clearance laptop access card handover" },
  grievance: { about: "Raise a concern, with or without your name", words: "complaint complain harassment harassed harassing harass bully bullying bullied posh anonymous whistleblower grievance unsafe unfair discrimination bribe fraud threatened touched" },
  engagement: { about: "How people feel, by theme, and what is being done", words: "engagement index score survey results theme action plan heatmap mood trend" },
  pulse: { about: "Short surveys, answered in a minute", words: "survey engagement mood poll" },
  "feedback-insights": { about: "Themes in what people are telling us", words: "sentiment trend feedback theme" },
  stories: { about: "The reports in plain sentences", words: "storyboard dashboard analytics insight narrative trend attrition headcount" },
  awards: { about: "Badges, points, nominations and gifts", words: "reward recognition badge points nominate winner gift redeem prize" },
  forms: { about: "Fill in a form, or make one without code", words: "form builder request custom studio survey field questionnaire automation app" },
  hours: { about: "Change a shift, plan overtime, fill in a timesheet", words: "shift roster rota overtime timesheet project hours night early extra" },
  reports: { about: "Build a report, or ask for one in words", words: "headcount attrition csv export analytics" },
  workforce: { about: "Planned people against people today", words: "headcount budget plan hiring cost" },
  approvals: { about: "Who approves what, and in which order", words: "hierarchy approver chain delegate" },
  access: { about: "See which pages any person can open, and the rule behind it", words: "role based access permission rights who can see security rbac" },
  state_rules: { about: "Leave, PF, gratuity and dues, state by state", words: "pf gratuity law statutory haryana karnataka dubai leave" },
  policies: { about: "Every HR rule, its tests and its history", words: "policy notice period rule version" },
  workflows: { about: "The steps of each process, as blocks", words: "process builder step automation" },
  "people-import": { about: "Bring people in from a spreadsheet", words: "upload csv excel bulk employees" },
  governance: { about: "Test the limits, or stop everything", words: "pause emergency stop ai provider security" },
  privacy: { about: "What the AI was shown, and what gets deleted", words: "dpdp personal data delete mask" },
  audit: { about: "Who did what, when and why", words: "audit trail log tamper" },
  runs: { about: "Follow any process step by step", words: "workflow onboarding status progress" },
};

// Every word typed must start a word in the page's name, description or extra words. Matches in the name come first.
/** The menu may be in another language; people still type the English name. */
const english = (page: object) => (page as { english?: string }).english || "";

export function findFeatures<T extends { id: string; label: string }>(pages: T[], query: string): T[] {
  const typed = query.toLowerCase().split(/\s+/).filter(Boolean);
  if (!typed.length) return pages;
  const starts = (text: string, word: string) => text.toLowerCase().split(/[\s,.]+/).some((w) => w.startsWith(word));
  return pages
    .map((page) => {
      const f = FEATURES[page.id] || { about: "", words: "" };
      const score = typed.map((w) => (starts(`${page.label} ${english(page)}`, w) ? 3 : starts(f.words, w) ? 2 : starts(f.about, w) ? 1 : 0));
      return { page, score: score.includes(0) ? 0 : score.reduce((a: number, b) => a + b, 0) };
    })
    .filter((r) => r.score > 0)
    .sort((a, b) => b.score - a.score)
    .map((r) => r.page);
}

// Words that say nothing about where to go. "I want to see my payslip" is about "payslip".
const FILLER = new Set(("a an the i im i'm me my we our you your to for of in on at is are was be been it its this that with and or do does did can could would should will " +
  "want need like have has had get go see show open find take where how what who when why which please some any about there from broken").split(" "));

/** For a whole sentence: pages are ranked by how many of its meaningful words they match, so extra words do no harm. */
export function askFeatures<T extends { id: string; label: string }>(pages: T[], sentence: string): T[] {
  const words = sentence.toLowerCase().split(/[^a-z0-9']+/).filter((w) => w.length > 1 && !FILLER.has(w));
  // "bills" finds "bill" and "claim" finds "claims"; short words must match exactly.
  const same = (a: string, b: string) => a === b || (Math.min(a.length, b.length) >= 4 && Math.abs(a.length - b.length) <= 3 && (a.startsWith(b) || b.startsWith(a)));
  const has = (text: string, word: string) => text.toLowerCase().split(/[\s,.]+/).some((w) => same(w, word));
  const ranked = pages
    .map((page) => {
      const f = FEATURES[page.id] || { about: "", words: "" };
      return { page, score: words.reduce((sum, w) => sum + (has(`${page.label} ${english(page)}`, w) ? 3 : has(f.words, w) ? 2 : has(f.about, w) ? 1 : 0), 0) };
    })
    .filter((r) => r.score > 0)
    .sort((a, b) => b.score - a.score);
  return ranked.filter((r) => r.score * 2 > ranked[0].score).map((r) => r.page);          // drop matches far weaker than the best
}
