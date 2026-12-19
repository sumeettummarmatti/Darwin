import { useState } from "react";
import { api } from "../api";
import { usePoll } from "../hooks";

// Goals: progress on what you agreed, smaller activities, work your manager gave you, and, for managers, their team.
const newKey = () => `gp-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
const day = (d?: string | null) => (d ? new Date(d.slice(0, 10) + "T00:00:00").toLocaleDateString("en-IN", { day: "numeric", month: "short" }) : "");
const TONE: Record<string, string> = { on_track: "ok", at_risk: "warn", on_hold: "", done: "ok" };
type Send = (path: string, body: any) => Promise<string>;

export default function GoalPlan() {
  const [data, reload, failed] = usePoll<any>("/api/goals", 8000);
  const [view, setView] = useState("mine");
  if (failed) return <div className="refusal">{failed}</div>;
  if (!data) return <div className="empty">Loading goals…</div>;
  const send: Send = async (path, body) => { try { await api.post(`/api/goals/${path}`, body); reload(); return ""; } catch (e: any) { return e.message; } };
  const views = [["mine", "Mine"], ...(data.team.length ? [["team", "My team"]] : []), ...(data.departments ? [["company", "Departments"]] : [])];
  return <div className="stack" style={{ gap: 16 }}>
    {views.length > 1 && <div className="tabs" role="tablist">{views.map(([id, l]) => <button key={id} role="tab" aria-selected={view === id} className={view === id ? "active" : ""} onClick={() => setView(id)}>{l}</button>)}</div>}
    {view === "mine" && <Mine data={data} send={send} />}
    {view === "team" && data.team.map((t: any) => <section key={t.person_id} className="panel panel-pad"><div className="row"><h2 style={{ margin: 0, fontSize: 18 }}>{t.name}</h2><span className="spacer" />{t.needs_update && <span className="tag warn">No update lately</span>}{!!t.goals.length && <b>{t.achievement}%</b>}</div>
      {t.goals.length ? t.goals.map((g: any) => <div key={g.id} className="goal-line"><span>{g.title}<span className="small muted"> {g.updates[0]?.note}</span></span><Bar n={g.percent} label={g.title} /><span>{g.percent}%</span></div>) : <p className="small muted">No agreed goals yet.</p>}</section>)}
    {view === "company" && <section className="panel panel-pad"><h2 style={{ margin: 0, fontSize: 18 }}>Average progress by department</h2><p className="small muted">Groups of fewer than three are never shown.</p>
      {data.departments.map((d: any) => <div key={d.name} className="goal-line"><span>{d.name}<span className="small muted"> {d.people} {d.people === 1 ? "person" : "people"}</span></span>{d.average === null ? <span className="small muted">Too few to show</span> : <Bar n={d.average} label={d.name} />}<span>{d.average === null ? "" : `${d.average}%`}</span></div>)}</section>}
  </div>;
}

const Bar = ({ n, label }: { n: number; label: string }) => <span className="goal-bar" role="img" aria-label={`${label}: ${n}%`}><i style={{ width: `${n}%` }} /></span>;

function Mine({ data, send }: { data: any; send: Send }) {
  const { goals, achievement, last_update } = data.mine;
  const total = goals.reduce((n: number, g: any) => n + g.activities.length, 0);
  return <>
    {!!goals.length && <section className="goal-sums"><div><b>{goals.length}</b>goals</div><div><b>{total}</b>activities</div><div><b>{achievement}%</b>average, by weight</div><div><b>{last_update ? day(last_update) : "Never"}</b>last update</div></section>}
    {data.from_manager.map((a: any) => <section key={a.id} className="panel panel-pad goal-given"><div><b>{a.title}</b><div className="small muted">From {a.from}. {a.target}{a.due && `, by ${day(a.due)}`}</div></div><Activity a={a} send={send} goals={goals} /></section>)}
    {goals.map((g: any) => <Goal key={g.id} g={g} data={data} send={send} />)}
    {!goals.length && <div className="empty">You have no agreed goals yet. Set them under My review; they appear here once your manager approves.</div>}
    <p className="small muted" style={{ margin: 0 }}>Progress is for you and your managers to talk about. It never sets a rating.</p></>;
}

function Activity({ a, send, goals }: { a: any; send: Send; goals?: any[] }) {
  const [error, setError] = useState("");
  const move = async (body: any) => setError(await send(`activities/${encodeURIComponent(a.id)}`, body));
  return <span className="row">{goals && goals.length > 0 && <select aria-label="Put it under a goal" value="" onChange={(e) => move({ goal_id: e.target.value })}><option value="">Put it under a goal</option>{goals.map((g) => <option key={g.id} value={g.id}>{g.title}</option>)}</select>}
    <select aria-label={`Progress on ${a.title}`} value={a.percent} onChange={(e) => move({ percent: +e.target.value })}>{[...new Set([0, 25, 50, 75, 100, a.percent])].sort((x, y) => x - y).map((n) => <option key={n} value={n}>{n}%</option>)}</select>{error && <span className="refusal small">{error}</span>}</span>;
}

function Goal({ g, data, send }: { g: any; data: any; send: Send }) {
  const [open, setOpen] = useState("");
  const toggle = (id: string) => setOpen(open === id ? "" : id);
  const close = () => setOpen("");
  return <section className="panel panel-pad stack goal">
    <div className="row"><div><b>{g.title}</b><div className="small muted">{g.measure}. Due {day(g.due)}</div></div><span className="spacer" /><div className="goal-fig"><b>{g.percent}%</b><span>done</span></div><div className="goal-fig"><b>{g.weight}%</b><span>weight</span></div>{g.state && <span className={`tag ${TONE[g.state]}`}>{data.states[g.state]}</span>}</div>
    <Bar n={g.percent} label={g.title} />
    {g.updates[0]?.note && <div className="small">{g.updates[0].note} <span className="muted">{day(g.updates[0].at)}</span></div>}
    {g.activities.map((a: any) => <div key={a.id} className="row goal-activity"><span>{a.title}<span className="small muted"> {a.target}{a.due && `, by ${day(a.due)}`}{a.from_person && ", given by your manager"}</span></span><span className="spacer" /><Activity a={a} send={send} /></div>)}
    {!!g.handed.length && <div><div className="small muted">With your team</div>{g.handed.map((a: any) => <div key={a.id} className="goal-line"><span>{a.name}: {a.title}<span className="small muted"> {a.target}</span></span><Bar n={a.percent} label={a.name} /><span>{a.percent}%</span></div>)}</div>}
    <div className="row"><button className="btn small" aria-expanded={open === "update"} onClick={() => toggle("update")}>Update progress</button><button className="btn small" aria-expanded={open === "activity"} onClick={() => toggle("activity")}>Add an activity</button>{!!data.team.length && <button className="btn small" aria-expanded={open === "hand"} onClick={() => toggle("hand")}>Hand to my team</button>}{g.updates.length > 1 && <button className="btn small ghost" aria-expanded={open === "past"} onClick={() => toggle("past")}>Past updates</button>}</div>
    {open === "update" && <Update g={g} states={data.states} send={send} done={close} />}
    {(open === "activity" || open === "hand") && <Work key={open} g={g} team={open === "hand" ? data.team : null} today={data.today} send={send} done={close} />}
    {open === "past" && g.updates.map((u: any, i: number) => <div key={i} className="small">{day(u.at)}: {u.percent}%, {data.states[u.state].toLowerCase()}. {u.note}</div>)}</section>;
}

function Update({ g, states, send, done }: { g: any; states: Record<string, string>; send: Send; done: () => void }) {
  const [form, setForm] = useState({ percent: g.percent, state: g.state || "on_track", note: "" });
  const [key] = useState(newKey);
  const [error, setError] = useState("");
  const save = async () => { const problem = await send("updates", { ...form, goal_id: g.id, idempotency_key: key }); setError(problem); if (!problem) done(); };
  return <div className="stack time-fix goal-form"><label>How far along: {form.percent}%<input type="range" min={0} max={100} step={5} value={form.percent} onChange={(e) => { const n = +e.target.value; setForm({ ...form, percent: n, state: n === 100 ? "done" : form.state === "done" ? "on_track" : form.state }); }} /></label>
    <label>How it is going<select value={form.state} onChange={(e) => setForm({ ...form, state: e.target.value, percent: e.target.value === "done" ? 100 : form.percent })}>{Object.entries(states).map(([id, l]) => <option key={id} value={id}>{l}</option>)}</select></label>
    <label>A line about it<input maxLength={500} value={form.note} onChange={(e) => setForm({ ...form, note: e.target.value })} /></label>{error && <div className="refusal small">{error}</div>}<div><button className="btn primary" onClick={save}>Save progress</button></div></div>;
}

function Work({ g, team, today, send, done }: { g: any; team: any[] | null; today: string; send: Send; done: () => void }) {
  const [form, setForm] = useState({ title: "", target: "", due: "" });
  const [people, setPeople] = useState<Record<string, string>>({});
  const [key] = useState(newKey);
  const [error, setError] = useState("");
  const save = async () => {
    const problem = team ? await send("hand-down", { goal_id: g.id, title: form.title, due: form.due, idempotency_key: key, people: Object.entries(people).map(([person_id, target]) => ({ person_id, target })) })
      : await send("activities", { ...form, goal_id: g.id, idempotency_key: key });
    setError(problem); if (!problem) done();
  };
  const tick = (id: string) => { const { [id]: had, ...rest } = people; setPeople(had === undefined ? { ...people, [id]: "" } : rest); };
  return <div className="stack time-fix goal-form"><label>What will be done<input maxLength={160} value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} /></label>
    <div className="hours-dates">{!team && <label>Target<input maxLength={80} value={form.target} onChange={(e) => setForm({ ...form, target: e.target.value })} /></label>}<label>By<input type="date" min={today} value={form.due} onChange={(e) => setForm({ ...form, due: e.target.value })} /></label></div>
    {team && <div className="goal-team">{team.map((t) => <div key={t.person_id} className="row"><label className="pay-choice"><input type="checkbox" checked={people[t.person_id] !== undefined} onChange={() => tick(t.person_id)} />{t.name}</label>{people[t.person_id] !== undefined && <input aria-label={`Target for ${t.name}`} placeholder="Their target" maxLength={80} value={people[t.person_id]} onChange={(e) => setPeople({ ...people, [t.person_id]: e.target.value })} />}</div>)}</div>}
    {error && <div className="refusal small">{error}</div>}<div><button className="btn primary" disabled={!form.title.trim() || (!!team && !Object.keys(people).length)} onClick={save}>{team ? "Hand it over" : "Add the activity"}</button></div></div>;
}
