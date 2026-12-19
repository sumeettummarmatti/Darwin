import { t as say } from "../languages";
import { useEffect, useState } from "react";
import { Bot, CalendarCheck, Plus, Trash2 } from "lucide-react";
import { api } from "../api";
import { useApp } from "../context";
import { usePoll } from "../hooks";
import Feedback from "./Feedback";
import GoalPlan from "./GoalPlan";

// Performance: the review cycle and improvement plans. The AI drafts a feedback summary;
// people approve goals, rate, calibrate, publish and decide plan outcomes.

type Goal = { title: string; measure: string; weight: number | string; due: string };
type Task = {
  id: string; kind: string; action: string | null; title: string; question: string; context_hash: string;
  approver_roles: string[]; next_role: string | null; approvals: { name: string; decision: string }[]; task?: string;
};
type Review = {
  person_id: string; name: string; title?: string; run_id: string; status: string; stage: string; step: string | null;
  goals: Goal[]; weight_total?: number; self_review?: string; comments: any[]; summary: any; recency: any;
  manager_rating?: number; calibrated_rating?: number; proposed_rating?: number; final_rating?: number; final_label?: string;
  pip_eligible?: boolean; acknowledged: boolean; task: Task | null;
};
type Pip = {
  run_id: string; person_id: string; name: string; status: string; reason?: string; final_rating?: number; goals: Goal[];
  start_date?: string; end_date?: string; checkin_every_days?: number; checkins: { date: string; past: boolean }[];
  started: boolean; checkins_booked: boolean; review_booked_for?: string; outcome?: string; exit_handed_over: boolean; task: Task | null;
};

const ROLE: Record<string, string> = {
  reporting_manager: "the manager", hr_business_partner: "the HR business partner", dept_head: "the department head",
  hr_head: "the HR Head", employee: "the employee",
};
const numberInput = { border: "1px solid var(--line)", borderRadius: "var(--r-sm)", padding: "6px 8px", width: 70, background: "var(--surface)" };
const textArea = { width: "100%", minHeight: 110, border: "1px solid var(--line)", borderRadius: "var(--r-sm)", padding: 10, background: "var(--surface)" };
const fmtDate = (d?: string | null) => (d ? new Date(d.length === 10 ? d + "T00:00:00" : d).toLocaleDateString("en-IN", { dateStyle: "medium" }) : "—");

export default function Performance() {
  const { user } = useApp();
  const [data, reload] = usePoll<any>(`/api/performance?user_id=${user.id}`, 4000);
  const roles = user.roles;
  const isHr = roles.some((r) => ["hr_business_partner", "hr_head", "dept_head"].includes(r));
  const isManager = roles.includes("reporting_manager");
  const tabs = [
    ...(user.person_id ? [["me", "My review"], ["goals", "Goals"], ["feedback", "Feedback"]] : []),
    ...(isManager ? [["team", "My team"]] : []),
    ...(isHr ? [["calibration", "Calibration"]] : []),
    ["pips", "Improvement plans"],
  ] as [string, string][];
  const [tab, setTab] = useState<string>(tabs[0][0]);
  useEffect(() => { if (!tabs.some(([id]) => id === tab)) setTab(tabs[0][0]); }, [user.id]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!data) return <div className="panel empty">Loading the review cycle…</div>;
  const policy = data.policy;
  return (
    <>
      <div className="page-head">
        <h1>{say("Performance")}</h1>
        <p>{policy.cycle.name}. The AI only drafts a summary of written feedback. People approve goals, choose ratings and decide outcomes.</p>
      </div>
      <CycleWindows cycle={policy.cycle} today={data.today} />
      <div className="row" style={{ margin: "12px 0" }}>
        {tabs.map(([id, label]) => (
          <button key={id} className={`btn small ${tab === id ? "primary" : ""}`} onClick={() => setTab(id)}>{label}</button>
        ))}
      </div>
      {tab === "me" && <EmployeeView data={data} reload={reload} />}
      {tab === "goals" && <GoalPlan />}
      {tab === "feedback" && <Feedback />}
      {tab === "team" && <TeamView data={data} reload={reload} />}
      {tab === "calibration" && <CalibrationView data={data} reload={reload} />}
      {tab === "pips" && <PipsView data={data} reload={reload} />}
    </>
  );
}

function CycleWindows({ cycle, today }: { cycle: any; today: string }) {
  const windows = [["Goals", cycle.goals_open, cycle.goals_close], ["Self review", cycle.self_review_open, cycle.self_review_close],
    ["Manager review", cycle.manager_review_open, cycle.manager_review_close], ["Calibration", cycle.calibration_open, cycle.calibration_close]];
  return (
    <section className="panel panel-pad row" style={{ gap: 18, flexWrap: "wrap" }}>
      {windows.map(([label, from, to]) => {
        const open = today >= from && today <= to;
        return (
          <div key={label} className="stack" style={{ gap: 2 }}>
            <span className="row" style={{ gap: 6 }}><b>{label}</b>{open && <span className="tag ok">Open now</span>}</span>
            <span className="small muted">{fmtDate(from)} to {fmtDate(to)}</span>
          </div>
        );
      })}
    </section>
  );
}

/** Answer the task or decision in front of you. The kernel checks your role; this only sends what you chose. */
function useAct(reload: () => void) {
  const { user, toast } = useApp();
  const [busy, setBusy] = useState(false);
  async function act(task: Task, values: Record<string, any> = {}, decision = "approve", done = "Saved.") {
    setBusy(true);
    try {
      await api.post(`/api/performance/act/${task.id}`, { user_id: user.id, decision, values, context_hash: task.context_hash });
      toast(done);
      reload();
    } catch (e: any) {
      toast(e.message);
    } finally {
      setBusy(false);
    }
  }
  const mayAct = (task: Task | null) => !!task && (task.next_role ? user.roles.includes(task.next_role) : task.approver_roles.some((r) => user.roles.includes(r)));
  return { act, busy, mayAct };
}

function WaitingFor({ task }: { task: Task }) {
  const who = task.next_role || task.approver_roles[0];
  return (
    <div className="small muted">
      {task.approvals.length > 0 && <>Approved by {task.approvals.map((a) => a.name).join(", ")}. </>}
      Waiting for {ROLE[who] || who.replace(/_/g, " ")}.
    </div>
  );
}

// ── employee ──────────────────────────────────────────────────────────────────

function EmployeeView({ data, reload }: { data: any; reload: () => void }) {
  const me = data.me;
  const { act, busy, mayAct } = useAct(reload);
  const [text, setText] = useState("");
  if (!me) return <div className="panel empty">Your login isn't linked to an employee record, so there is no review to show.</div>;
  const review: Review | null = me.review;
  if (!review || ["closed", "cancelled"].includes(review.status)) {
    return (
      <div className="stack" style={{ gap: 16 }}>
        {review && <div className="notice">Your manager sent your last goals back. Change them and send them again.</div>}
        <GoalEditor policy={data.policy} reload={reload} initial={review?.goals} />
      </div>
    );
  }
  const task = review.task;
  return (
    <div className="stack" style={{ gap: 16 }}>
      <section className="panel panel-pad">
        <div className="row"><h2 style={{ margin: 0 }}>Your review</h2><span className="spacer" /><span className="tag">{review.stage}</span></div>
        <GoalsTable goals={review.goals} required={data.policy.goals.weight_total} />
      </section>
      {review.final_rating && (
        <section className="panel panel-pad">
          <h2>Your final rating</h2>
          <div className="row" style={{ gap: 12 }}><span style={{ fontSize: 34, fontWeight: 700 }}>{review.final_rating}</span><b>{review.final_label}</b></div>
          <p className="small muted">Chosen by your manager, checked in calibration and published by the HR Head. The AI did not rate you.</p>
          {review.acknowledged && <span className="tag ok">You've read it</span>}
        </section>
      )}
      {task && task.task === "self_review" && mayAct(task) && (
        <section className="panel panel-pad">
          <h2>Write your self review</h2>
          <p className="sub">{task.question} Your manager reads this next to feedback from colleagues.</p>
          <textarea style={textArea} value={text} onChange={(e) => setText(e.target.value)} placeholder="What went well, what was hard, what you learned." />
          <div className="row" style={{ marginTop: 8 }}>
            <button className="btn primary" disabled={busy || text.trim().length < 20} onClick={() => act(task, { self_review: text }, "submit", "Self review sent.")}>Send self review</button>
            <span className="small muted">{text.trim().length < 20 ? "Write a few sentences first." : ""}</span>
          </div>
        </section>
      )}
      {task && task.task === "acknowledge" && mayAct(task) && (
        <section className="panel panel-pad">
          <h2>Confirm you've read your rating</h2>
          <p className="sub">Confirming means you've read it, not that you agree. You can add a comment.</p>
          <textarea style={{ ...textArea, minHeight: 60 }} value={text} onChange={(e) => setText(e.target.value)} placeholder="Optional comment" />
          <button className="btn primary" style={{ marginTop: 8 }} disabled={busy} onClick={() => act(task, { comment: text }, "submit", "Thanks. Your manager can see you've read it.")}>I've read it</button>
        </section>
      )}
      {task && !mayAct(task) && <section className="panel panel-pad"><WaitingFor task={task} /></section>}
      {me.pip && <PipCard pip={me.pip} reload={reload} />}
    </div>
  );
}

function GoalsTable({ goals, required }: { goals: Goal[]; required: number }) {
  const total = goals.reduce((s, g) => s + Number(g.weight || 0), 0);
  if (!goals.length) return <div className="empty">No goals yet.</div>;
  return (
    <table className="t" style={{ marginTop: 8 }}>
      <thead><tr><th>Goal</th><th>How it's measured</th><th>Weight</th><th>Due</th></tr></thead>
      <tbody>
        {goals.map((g, i) => <tr key={i}><td>{g.title}</td><td>{g.measure}</td><td>{g.weight}%</td><td>{fmtDate(g.due)}</td></tr>)}
        <tr><td colSpan={2} className="small muted">Total</td><td colSpan={2}><span className={`tag ${total === required ? "ok" : "warn"}`}>{total}%</span></td></tr>
      </tbody>
    </table>
  );
}

function GoalEditor({ policy, reload, initial }: { policy: any; reload: () => void; initial?: Goal[] }) {
  const { user, toast } = useApp();
  const blank = (): Goal => ({ title: "", measure: "", weight: "", due: "" });
  const [goals, setGoals] = useState<Goal[]>(initial?.length ? initial : [blank(), blank(), blank()]);
  const [check, setCheck] = useState<any>(null);
  useEffect(() => {
    const t = setTimeout(() => api.post("/api/performance/goals/check", { goals }).then(setCheck).catch(() => setCheck(null)), 250);
    return () => clearTimeout(t);
  }, [goals]);
  const set = (i: number, k: keyof Goal, v: string) => setGoals((gs) => gs.map((g, j) => (j === i ? { ...g, [k]: v } : g)));
  const out = check?.outputs || {};
  const rules = policy.goals;
  async function submit() {
    try {
      await api.post("/api/performance/goals", { user_id: user.id, goals });
      toast("Goals sent to your manager for approval.");
      reload();
    } catch (e: any) {
      toast(e.message);
    }
  }
  const lines: [boolean | undefined, string][] = [
    [out.weights_ok, `Weights add up to ${check?.facts?.weight_total ?? 0}% (they need to add up to ${rules.weight_total}%, each above zero)`],
    [out.count_ok, `${check?.facts?.goal_count ?? 0} goals (between ${rules.min_count} and ${rules.max_count})`],
    [out.measures_ok, "Every goal says how it will be measured"],
    [out.due_dates_ok, "Every goal has a due date"],
  ];
  return (
    <section className="panel panel-pad">
      <h2>Set your goals</h2>
      <p className="sub">Your manager approves them. The checks below come from the same rules the approval uses.</p>
      <table className="t">
        <thead><tr><th>Goal</th><th>How it's measured</th><th>Weight %</th><th>Due</th><th /></tr></thead>
        <tbody>
          {goals.map((g, i) => (
            <tr key={i}>
              <td><input value={g.title} onChange={(e) => set(i, "title", e.target.value)} placeholder="What you'll achieve" style={{ width: "100%" }} /></td>
              <td><input value={g.measure} onChange={(e) => set(i, "measure", e.target.value)} placeholder="How you'll know" style={{ width: "100%" }} /></td>
              <td><input type="number" min={0} max={100} value={g.weight} onChange={(e) => set(i, "weight", e.target.value)} style={numberInput} /></td>
              <td><input type="date" value={g.due} onChange={(e) => set(i, "due", e.target.value)} /></td>
              <td><button className="btn small ghost" aria-label="Remove goal" onClick={() => setGoals((gs) => gs.filter((_, j) => j !== i))}><Trash2 size={14} /></button></td>
            </tr>
          ))}
        </tbody>
      </table>
      <div className="row" style={{ marginTop: 8 }}>
        <button className="btn small" onClick={() => setGoals((gs) => [...gs, blank()])}><Plus size={14} /> Add a goal</button>
      </div>
      <div className="stack" style={{ gap: 4, marginTop: 12 }}>
        {lines.map(([ok, text]) => (
          <div key={text} className="row" style={{ gap: 8 }}><span className={`tag ${ok ? "ok" : "warn"}`}>{ok ? "OK" : "Not yet"}</span><span className="small">{text}</span></div>
        ))}
      </div>
      <button className="btn primary" style={{ marginTop: 12 }} disabled={!check?.ok} onClick={submit}>Send to my manager</button>
    </section>
  );
}

// ── manager ───────────────────────────────────────────────────────────────────

function TeamView({ data, reload }: { data: any; reload: () => void }) {
  const reviews: Review[] = data.reviews;
  const [sel, setSel] = useState<string | null>(null);
  const { mayAct } = useAct(reload);
  const current = reviews.find((r) => r.person_id === sel) || reviews[0];
  if (!reviews.length) return <div className="panel empty">No one is in the review cycle yet. Employees appear here when they send their goals.</div>;
  return (
    <div className="split">
      <section className="panel">
        <table className="t"><tbody>
          {reviews.map((r) => (
            <tr key={r.person_id} className={`click ${current?.person_id === r.person_id ? "sel" : ""}`} onClick={() => setSel(r.person_id)}>
              <td>
                <div className="row"><b>{r.name}</b><span className="spacer" />{mayAct(r.task) && <span className="tag seal">Your turn</span>}</div>
                <div className="small muted">{r.title} · {r.stage}</div>
              </td>
            </tr>
          ))}
        </tbody></table>
      </section>
      {current && <TeamMember key={current.run_id} review={current} policy={data.policy} reload={reload} />}
    </div>
  );
}

function TeamMember({ review, policy, reload }: { review: Review; policy: any; reload: () => void }) {
  const { user } = useApp();
  const { act, busy, mayAct } = useAct(reload);
  const [rating, setRating] = useState<number | null>(null);
  const [refusal, setRefusal] = useState<any>(null);
  const task = review.task;
  async function askAi() {
    setRefusal(await api.post("/api/performance/ask-ai-to-rate", { run_id: review.run_id, user_id: user.id }));
  }
  return (
    <div className="stack" style={{ gap: 16 }}>
      <section className="panel panel-pad">
        <div className="row"><h2 style={{ margin: 0 }}>{review.name}</h2><span className="spacer" /><span className="tag">{review.stage}</span></div>
        <GoalsTable goals={review.goals} required={policy.goals.weight_total} />
        {task?.action === "perf.goals_approve" && (
          mayAct(task) ? (
            <div className="row" style={{ marginTop: 12 }}>
              <button className="btn primary" disabled={busy} onClick={() => act(task, {}, "approve", "Goals approved.")}>Approve goals</button>
              <button className="btn" disabled={busy} onClick={() => act(task, {}, "reject", "Goals sent back.")}>Send back</button>
            </div>
          ) : <WaitingFor task={task} />
        )}
      </section>

      {task?.task === "feedback" && (mayAct(task) ? <CommentsEditor personId={review.person_id} task={task} act={act} busy={busy} /> : <section className="panel panel-pad"><WaitingFor task={task} /></section>)}
      {task?.task === "self_review" && <div className="notice">Waiting for {review.name.split(" ")[0]}'s self review.</div>}

      {review.summary && <SummaryPanel summary={review.summary} recency={review.recency} />}

      {(task?.action === "perf.rate" || review.manager_rating) && (
        <section className="panel panel-pad">
          <h2>Rating</h2>
          {review.manager_rating ? (
            <p>You rated {review.manager_rating}: {policy.rating_labels[review.manager_rating]}.</p>
          ) : task && mayAct(task) ? (
            <>
              <p className="sub">You choose. The summary above is a draft to check, not a recommendation.</p>
              <RatingPicker labels={policy.rating_labels} value={rating} onChange={setRating} />
              <div className="row" style={{ marginTop: 12 }}>
                <button className="btn primary" disabled={busy || !rating} onClick={() => act(task, { rating }, "approve", "Rating saved. It goes to calibration next.")}>Save my rating</button>
                <button className="btn" onClick={askAi}><Bot size={15} /> Ask AI to rate</button>
              </div>
            </>
          ) : task && <WaitingFor task={task} />}
          {refusal && (
            <div className="refusal" style={{ marginTop: 12 }}>
              <b>{refusal.refused ? "The platform refused." : "Unexpected: the AI was allowed."}</b> Only a person may give a rating, so HR Autopilot
              blocked the AI before anything happened and wrote it in the history log.
              <div className="small muted" style={{ marginTop: 4 }}>{refusal.reason}</div>
            </div>
          )}
        </section>
      )}
      {review.final_rating && <section className="panel panel-pad"><b>Published:</b> {review.final_rating}, {review.final_label}{review.acknowledged ? " · read by the employee" : " · not read yet"}</section>}
    </div>
  );
}

function RatingPicker({ labels, value, onChange }: { labels: Record<string, string>; value: number | null; onChange: (n: number) => void }) {
  return (
    <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>
      {Object.entries(labels).map(([n, label]) => (
        <button key={n} className={`btn small ${value === Number(n) ? "primary" : ""}`} onClick={() => onChange(Number(n))} title={label}>
          {n} · {label}
        </button>
      ))}
    </div>
  );
}

function SummaryPanel({ summary, recency }: { summary: any; recency: any }) {
  const sources: any[] = Array.isArray(summary.sources) ? summary.sources : [];
  const notes: any[] = [...(summary.strengths || []), ...(summary.growth_areas || [])];
  const ref = (item: any) => notes.indexOf(item) + 1;
  const dropped: any[] = Array.isArray(summary.dropped) ? summary.dropped : [];
  const Sentence = ({ item }: { item: any }) => <li>{item.text} <a href={`#note-${ref(item)}`} className="small"><sup>[{ref(item)}]</sup></a></li>;
  return (
    <section className="panel panel-pad">
      <div className="row"><h2 style={{ margin: 0 }}>Feedback summary</h2><span className="tag agent">AI draft — check before using</span></div>
      {recency && (
        recency.recency_flag
          ? <div className="notice" style={{ marginTop: 10, borderLeftColor: "var(--rule)", background: "var(--rule-soft)" }}>
              Most evidence is from the last {recency.window_weeks} weeks ({recency.recent_share_pct}% of dated comments). Ask about the rest of the year before rating.
            </div>
          : <div className="small muted" style={{ marginTop: 8 }}>{recency.recent_share_pct}% of the dated comments are from the last {recency.window_weeks} weeks. Checked by rule, not by the AI.</div>
      )}
      <div className="grid g2" style={{ marginTop: 12 }}>
        <div><b>Strengths</b><ul>{(summary.strengths || []).map((s: any, i: number) => <Sentence key={i} item={s} />)}</ul></div>
        <div><b>Growth areas</b><ul>{(summary.growth_areas || []).map((s: any, i: number) => <Sentence key={i} item={s} />)}</ul>
          {!(summary.growth_areas || []).length && <div className="small muted">None found in the comments.</div>}</div>
      </div>
      <div className="stack small" style={{ gap: 6, marginTop: 8, borderTop: "1px solid var(--line-2)", paddingTop: 8 }}>
        {notes.map((n, i) => {
          const src = sources.find((s) => s.id === n.source);
          const text: string = src?.text || "";
          const [a, b] = n.span || [0, 0];
          return (
            <div key={i} id={`note-${i + 1}`}>
              <b>[{i + 1}]</b> {src?.author || n.source}: <span className="muted">{text.slice(0, a)}</span><mark>{text.slice(a, b)}</mark><span className="muted">{text.slice(b)}</span>
            </div>
          );
        })}
      </div>
      {dropped.length > 0 && (
        <div className="small muted" style={{ marginTop: 8 }}>
          {dropped.length} AI sentence{dropped.length > 1 ? "s were" : " was"} removed because {dropped.length > 1 ? "they" : "it"} could not be traced to a comment or read like a rating:
          {dropped.map((d, i) => <div key={i}>· “{d.text}” ({d.reason})</div>)}
        </div>
      )}
    </section>
  );
}

function CommentsEditor({ personId, task, act, busy }: { personId: string; task: Task; act: (t: Task, v: any, d: string, m: string) => void; busy: boolean }) {
  const today = new Date().toISOString().slice(0, 10);
  const [rows, setRows] = useState([{ author: "", date: today, text: "" }]);
  // What colleagues wrote on the Feedback tab comes in by itself. The manager still reads it and sends it.
  useEffect(() => { api.get<any>("/api/feedback").then((f) => {
    const given = (f.team.find((t: any) => t.person_id === personId)?.asks || []).filter((a: any) => a.state === "given");
    if (given.length) setRows((rs) => [...given.map((a: any) => ({ author: a.name.split(" ")[0], date: a.date, text: a.text })), ...rs]);
  }).catch(() => {}); }, [personId]);
  const set = (i: number, k: string, v: string) => setRows((rs) => rs.map((r, j) => (j === i ? { ...r, [k]: v } : r)));
  const ready = rows.filter((r) => r.author.trim() && r.text.trim() && r.date);
  return (
    <section className="panel panel-pad">
      <h2>Add feedback comments</h2>
      <p className="sub">What colleagues wrote is already here. Add your own comments, each with its date. The AI sees first names only, and no dates.</p>
      <div className="stack">
        {rows.map((r, i) => (
          <div key={i} className="stack" style={{ gap: 6, borderBottom: "1px solid var(--line-2)", paddingBottom: 8 }}>
            <div className="row">
              <input value={r.author} onChange={(e) => set(i, "author", e.target.value)} placeholder="Who said it (first name)" />
              <input type="date" value={r.date} onChange={(e) => set(i, "date", e.target.value)} />
            </div>
            <textarea style={{ ...textArea, minHeight: 60 }} value={r.text} onChange={(e) => set(i, "text", e.target.value)} placeholder="What they said" />
          </div>
        ))}
      </div>
      <div className="row" style={{ marginTop: 8 }}>
        <button className="btn small" onClick={() => setRows((rs) => [...rs, { author: "", date: today, text: "" }])}><Plus size={14} /> Add another</button>
        <span className="spacer" />
        <button className="btn primary" disabled={busy || !ready.length}
          onClick={() => act(task, { comments: ready.map((r, i) => ({ id: `c${i + 1}`, author: r.author.trim().split(" ")[0], date: r.date, text: r.text.trim() })) }, "submit", "Comments saved. The AI summary is being drafted.")}>
          Save {ready.length} comment{ready.length === 1 ? "" : "s"}
        </button>
      </div>
    </section>
  );
}

// ── HR: calibration and publishing ────────────────────────────────────────────

function CalibrationView({ data, reload }: { data: any; reload: () => void }) {
  const { user, toast } = useApp();
  const { act, busy, mayAct } = useAct(reload);
  const policy = data.policy;
  const reviews: Review[] = data.reviews;
  const rated = reviews.filter((r) => r.final_rating || r.proposed_rating);
  const ratingOf = (r: Review) => r.final_rating || r.proposed_rating || 0;
  const scale = Object.keys(policy.rating_labels).map(Number);
  const inCalibration = reviews.filter((r) => r.task?.action === "perf.calibrate");
  const ready = reviews.filter((r) => r.task?.action === "perf.final_rating");
  const eligible = reviews.filter((r) => r.pip_eligible && !data.pips.some((p: Pip) => p.person_id === r.person_id && p.status !== "closed"));
  const [choice, setChoice] = useState<Record<string, number>>({});
  const [pipFor, setPipFor] = useState<Review | null>(null);
  const max = Math.max(1, ...scale.map((n) => rated.filter((r) => ratingOf(r) === n).length), ...scale.map((n) => (policy.guideline_pct[n] / 100) * rated.length));

  async function publish() {
    try {
      const r = await api.post("/api/performance/publish", { user_id: user.id });
      toast(r.published.length ? `Published ${r.published.length} rating${r.published.length > 1 ? "s" : ""}. Each has its own receipt.` : "Nothing left to publish.");
      reload();
    } catch (e: any) {
      toast(e.message);
    }
  }
  return (
    <div className="stack" style={{ gap: 16 }}>
      <section className="panel panel-pad">
        <h2>Ratings so far</h2>
        <p className="sub">Dark bars: people at each rating ({rated.length} rated). Faint bars: the guideline for that many people. The guideline is for discussion only; nothing enforces it.</p>
        <div className="stack" style={{ gap: 10 }}>
          {scale.map((n) => {
            const people = rated.filter((r) => ratingOf(r) === n);
            const guide = (policy.guideline_pct[n] / 100) * rated.length;
            return (
              <div key={n} className="row" style={{ gap: 12, alignItems: "center" }}>
                <div style={{ width: 210 }}><b>{n}</b> <span className="small muted">{policy.rating_labels[n]}</span></div>
                <div style={{ flex: 1, position: "relative", height: 22 }}>
                  <div title={`Guideline: ${policy.guideline_pct[n]}%`} style={{ position: "absolute", inset: 0, width: `${(guide / max) * 100}%`, background: "var(--agent-soft)", borderRadius: 4 }} />
                  <div style={{ position: "absolute", top: 5, bottom: 5, left: 0, width: `${(people.length / max) * 100}%`, background: "var(--agent)", borderRadius: 3 }} />
                </div>
                <div className="small" style={{ width: 220 }}>{people.map((p) => p.name.split(" ")[0]).join(", ") || <span className="muted">no one</span>}</div>
              </div>
            );
          })}
        </div>
      </section>

      <section className="panel panel-pad">
        <h2>In calibration</h2>
        {!inCalibration.length && <div className="empty">No one is waiting for calibration. Ratings arrive here after managers save them.</div>}
        <table className="t"><tbody>
          {inCalibration.map((r) => {
            const value = choice[r.person_id] ?? r.calibrated_rating ?? r.manager_rating ?? null;
            return (
              <tr key={r.person_id}>
                <td style={{ width: 200 }}><b>{r.name}</b><div className="small muted">Manager rated {r.manager_rating}</div></td>
                <td>
                  {mayAct(r.task) ? (
                    <>
                      <RatingPicker labels={Object.fromEntries(scale.map((n) => [n, String(n)]))} value={value} onChange={(n) => setChoice((c) => ({ ...c, [r.person_id]: n }))} />
                      <button className="btn small primary" style={{ marginTop: 6 }} disabled={busy || !value}
                        onClick={() => act(r.task!, { calibrated_rating: value }, "approve", "Calibration recorded.")}>Confirm {value}</button>
                      {r.task!.approvals.length > 0 && <div className="small muted">Already confirmed by {r.task!.approvals.map((a) => a.name).join(", ")}.</div>}
                    </>
                  ) : <WaitingFor task={r.task!} />}
                </td>
              </tr>
            );
          })}
        </tbody></table>
      </section>

      <section className="panel panel-pad row">
        <div><b>Ready to publish: {ready.length}</b><div className="small muted">{ready.map((r) => `${r.name} (${r.proposed_rating})`).join(", ") || "Nothing calibrated yet."}</div></div>
        <span className="spacer" />
        <button className="btn primary" disabled={!ready.length || !ready.some((r) => mayAct(r.task))} onClick={publish}>Publish final ratings</button>
      </section>
      {ready.length > 0 && !ready.some((r) => mayAct(r.task)) && <div className="small muted">Only the HR Head can publish. Switch "You are" to Deepa to try it.</div>}

      <section className="panel panel-pad">
        <h2>Improvement plans</h2>
        <p className="sub">A plan is possible when the final rating is {policy.pip.eligible_at_or_below} or lower. HR starts it; the rule sets its length ({policy.pip.duration_days} days) and check-ins (every {policy.pip.checkin_every_days} days).</p>
        {!eligible.length && <div className="small muted">No one needs a plan right now.</div>}
        {eligible.map((r) => (
          <div key={r.person_id} className="row"><b>{r.name}</b><span className="small muted">final rating {r.final_rating}</span><span className="spacer" />
            <button className="btn small" onClick={() => setPipFor(r)}>Start an improvement plan</button></div>
        ))}
        {pipFor && <PipStarter review={pipFor} onDone={() => { setPipFor(null); reload(); }} />}
      </section>
    </div>
  );
}

function PipStarter({ review, onDone }: { review: Review; onDone: () => void }) {
  const { user, toast } = useApp();
  const [reason, setReason] = useState("");
  const [goals, setGoals] = useState<Goal[]>([{ title: "", measure: "", weight: 0, due: "" }]);
  const set = (i: number, k: keyof Goal, v: string) => setGoals((gs) => gs.map((g, j) => (j === i ? { ...g, [k]: v } : g)));
  async function start() {
    try {
      await api.post("/api/performance/pip", { user_id: user.id, person_id: review.person_id, reason, goals });
      toast("Plan prepared. Confirm it under Improvement plans to start it.");
      onDone();
    } catch (e: any) {
      toast(e.message);
    }
  }
  return (
    <div className="stack" style={{ marginTop: 12, borderTop: "1px solid var(--line-2)", paddingTop: 12 }}>
      <b>Plan for {review.name}</b>
      <input value={reason} onChange={(e) => setReason(e.target.value)} placeholder="Why, in one sentence" />
      {goals.map((g, i) => (
        <div key={i} className="row">
          <input value={g.title} onChange={(e) => set(i, "title", e.target.value)} placeholder="Goal" />
          <input value={g.measure} onChange={(e) => set(i, "measure", e.target.value)} placeholder="How it's measured" />
          <input type="date" value={g.due} onChange={(e) => set(i, "due", e.target.value)} />
        </div>
      ))}
      <div className="row">
        <button className="btn small" onClick={() => setGoals((gs) => [...gs, { title: "", measure: "", weight: 0, due: "" }])}><Plus size={14} /> Add a goal</button>
        <span className="spacer" />
        <button className="btn primary" onClick={start}>Prepare the plan</button>
      </div>
    </div>
  );
}

// ── improvement plans ─────────────────────────────────────────────────────────

function PipsView({ data, reload }: { data: any; reload: () => void }) {
  const pips: Pip[] = data.pips;
  if (!pips.length) return <div className="panel empty">No improvement plans. HR can start one from Calibration when a final rating allows it.</div>;
  return <div className="stack" style={{ gap: 16 }}>{pips.map((p) => <PipCard key={p.run_id} pip={p} reload={reload} />)}</div>;
}

function PipCard({ pip, reload }: { pip: Pip; reload: () => void }) {
  const { act, busy, mayAct } = useAct(reload);
  const [outcome, setOutcome] = useState("passed");
  const task = pip.task;
  return (
    <section className="panel panel-pad">
      <div className="row"><h2 style={{ margin: 0 }}>{pip.name}</h2><span className="spacer" />
        <span className={`tag ${pip.outcome ? "ok" : pip.started ? "warn" : ""}`}>{pip.outcome || (pip.started ? "In progress" : "Not started yet")}</span></div>
      {pip.reason && <p className="small muted">{pip.reason}</p>}
      <p className="small">{fmtDate(pip.start_date)} to {fmtDate(pip.end_date)}, check-in every {pip.checkin_every_days} days.</p>
      <table className="t">
        <thead><tr><th>Goal</th><th>How it's measured</th><th>Due</th></tr></thead>
        <tbody>{pip.goals.map((g, i) => <tr key={i}><td>{g.title}</td><td>{g.measure}</td><td>{fmtDate(g.due)}</td></tr>)}</tbody>
      </table>
      <div className="row" style={{ gap: 14, marginTop: 12, flexWrap: "wrap" }}>
        {pip.checkins.map((c) => (
          <span key={c.date} className={`tag ${c.past ? "ok" : ""}`}><CalendarCheck size={12} /> {fmtDate(c.date)}{c.past ? " · held" : ""}</span>
        ))}
        <span className="tag seal">Review {fmtDate(pip.end_date)}</span>
      </div>
      <div className="small muted" style={{ marginTop: 6 }}>
        {pip.checkins_booked ? "Check-ins were booked in the calendar automatically." : "Check-ins are booked once HR confirms the plan."}
      </div>
      {task?.action === "discipline.pip_initiate" && (mayAct(task) ? (
        <div className="row" style={{ marginTop: 12 }}>
          <button className="btn primary" disabled={busy} onClick={() => act(task, {}, "approve", "Plan started. Check-ins booked.")}>Start the plan</button>
          <button className="btn" disabled={busy} onClick={() => act(task, {}, "reject", "Plan cancelled.")}>Don't start</button>
        </div>
      ) : <WaitingFor task={task} />)}
      {task?.action === "perf.pip_outcome" && (mayAct(task) ? (
        <div className="row" style={{ marginTop: 12 }}>
          <select value={outcome} onChange={(e) => setOutcome(e.target.value)}>
            <option value="passed">Passed</option><option value="extended">Extended</option><option value="exit">Exit</option>
          </select>
          <button className="btn primary" disabled={busy} onClick={() => act(task, { outcome }, "approve", "Outcome recorded.")}>Confirm outcome</button>
          {task.approvals.length > 0 && <span className="small muted">Already confirmed by {task.approvals.map((a) => a.name).join(", ")}.</span>}
        </div>
      ) : <WaitingFor task={task} />)}
      {pip.started && !pip.outcome && !task && <div className="small muted" style={{ marginTop: 8 }}>The outcome is decided by HR after the review on {fmtDate(pip.end_date)}.</div>}
      {pip.exit_handed_over && <div className="refusal" style={{ marginTop: 12 }}>Handed over as an involuntary exit. The HR Head and Legal still decide the termination itself.</div>}
    </section>
  );
}
