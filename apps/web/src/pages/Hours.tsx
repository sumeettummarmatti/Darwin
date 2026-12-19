import { t as say } from "../languages";
import { useState } from "react";
import { api } from "../api";
import { usePoll } from "../hooks";

// Shifts and hours: ask for a shift change or overtime, fill in the week, and, for managers, see the team's week.
const newKey = () => `hr-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
const at = (d: string) => new Date(`${d}T00:00:00`);
const nice = (d: string) => at(d).toLocaleDateString("en-IN", { day: "numeric", month: "short" });
const weekday = (d: string) => at(d).toLocaleDateString("en-IN", { weekday: "short", day: "numeric" });
const STATE: Record<string, [string, string]> = { waiting: ["Waiting for your manager", "warn"], approved: ["Approved", "ok"], turned_down: ["Turned down", "seal"] };
type Send = (body: any) => Promise<string>;

export default function Hours() {
  const [data, reload, error] = usePoll<any>("/api/hours", 8000);
  const [tab, setTab] = useState("ask");
  if (error) return <div className="refusal">{error}</div>;
  if (!data) return <div className="empty">Loading your hours…</div>;
  const send: Send = async (body) => { try { await api.post("/api/hours", body); reload(); return ""; } catch (e: any) { return e.message; } };
  const tabs = [["ask", "Ask for a change"], ["timesheet", "Timesheet"], ...(data.team.length ? [["team", "My team's week"]] : [])];
  const says = (r: any) => r.kind === "shift" ? `${data.shifts[r.detail.shift]}, ${nice(r.first_day)} to ${nice(r.last_day)}` : r.kind === "overtime" ? `${r.detail.minutes / 60} extra hours on ${nice(r.first_day)}` : `Timesheet, week of ${nice(r.first_day)}: ${r.detail.lines.reduce((n: number, l: any) => n + l.minutes, 0) / 60} hours`;
  return (
    <>
      <div className="page-head"><h1>{say("Shifts and hours")}</h1><p>Your shift today: {data.shifts[data.shift]}. Your manager decides every request.</p></div>
      <div className="row org-bar"><div className="seg" role="group" aria-label="View">{tabs.map(([id, label]) => <button key={id} aria-pressed={tab === id} className={`btn ${tab === id ? "primary" : ""}`} onClick={() => setTab(id)}>{label}</button>)}</div></div>
      {tab === "ask" && <div className="hours-two"><Shift data={data} send={send} /><Overtime data={data} send={send} /></div>}
      {tab === "timesheet" && <Timesheet data={data} send={send} />}
      {tab === "team" && <Team team={data.team} />}
      {tab !== "team" && <section className="panel panel-pad" style={{ marginTop: 16 }}><h2 style={{ margin: 0, fontSize: 18 }}>Your requests</h2>{data.requests.length ? data.requests.map((r: any) => <div key={r.id} className="row award-row"><span>{says(r)}</span><span className="spacer" /><span className={`tag ${STATE[r.state][1]}`}>{STATE[r.state][0]}</span></div>) : <p className="muted">You have not asked for anything yet.</p>}</section>}
    </>
  );
}

// One form: its own error, and a key that changes only after a request has gone through.
function useForm(send: Send, empty: any) {
  const [form, setForm] = useState<any>(empty);
  const [key, setKey] = useState(newKey);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const submit = async (extra = {}) => { setBusy(true); const problem = await send({ ...form, ...extra, idempotency_key: key }); setBusy(false); setError(problem); if (!problem) { setForm(empty); setKey(newKey()); } };
  return { form, set: (change: any) => setForm({ ...form, ...change }), error, busy, submit };
}

function Shift({ data, send }: { data: any; send: Send }) {
  const { form, set, error, busy, submit } = useForm(send, { kind: "shift", shift: "", from: "", to: "", reason: "" });
  return <section className="panel panel-pad stack time-fix"><h2>Change my shift</h2>
    <label>Shift<select value={form.shift} onChange={(e) => set({ shift: e.target.value })}><option value="">Choose a shift</option>{Object.entries(data.shifts).map(([id, l]) => <option key={id} value={id}>{l as string}</option>)}</select></label>
    <div className="hours-dates"><label>From<input type="date" min={data.today} value={form.from} onChange={(e) => set({ from: e.target.value, to: form.to || e.target.value })} /></label><label>To<input type="date" min={form.from || data.today} value={form.to} onChange={(e) => set({ to: e.target.value })} /></label></div>
    <label>Why<input maxLength={200} value={form.reason} onChange={(e) => set({ reason: e.target.value })} /></label>{error && <div className="refusal small">{error}</div>}
    <div><button className="btn primary" disabled={busy || !form.shift || !form.from || !form.to || !form.reason.trim()} onClick={() => submit()}>Ask my manager</button></div></section>;
}

function Overtime({ data, send }: { data: any; send: Send }) {
  const { form, set, error, busy, submit } = useForm(send, { kind: "overtime", from: "", hours: "1", reason: "" });
  return <section className="panel panel-pad stack time-fix"><h2>Plan overtime</h2><p className="small muted" style={{ margin: 0 }}>{data.overtime_left / 60} hours left to plan this month.</p>
    <div className="hours-dates"><label>Day<input type="date" min={data.today} value={form.from} onChange={(e) => set({ from: e.target.value })} /></label><label>Extra hours<input type="number" min="0.5" max="3" step="0.5" value={form.hours} onChange={(e) => set({ hours: e.target.value })} /></label></div>
    <label>Why<input maxLength={200} value={form.reason} onChange={(e) => set({ reason: e.target.value })} /></label>{error && <div className="refusal small">{error}</div>}
    <div><button className="btn primary" disabled={busy || !form.from || !form.reason.trim()} onClick={() => submit()}>Ask my manager</button></div></section>;
}

function Timesheet({ data, send }: { data: any; send: Send }) {
  const { form, set, error, busy, submit } = useForm(send, { kind: "timesheet", hours: {} });
  const [back, setBack] = useState(0);
  const week: string[] = data.week.map((d: string) => { const day = at(d); day.setDate(day.getDate() - 7 * back); return `${day.getFullYear()}-${String(day.getMonth() + 1).padStart(2, "0")}-${String(day.getDate()).padStart(2, "0")}`; });
  const value = (project: string, day: string) => form.hours[`${project}|${day}`] || "";
  const projects = Object.entries(data.projects) as [string, string][];
  const sum = (list: string[]) => list.reduce((n, v) => n + (Number(v) || 0), 0);
  const sent = data.requests.find((r: any) => r.kind === "timesheet" && r.first_day === week[0] && r.state !== "turned_down");
  const lines = projects.flatMap(([id]) => week.map((day) => ({ project: id, day, hours: value(id, day) }))).filter((l) => l.hours);
  return <section className="panel panel-pad"><div className="row"><h2 style={{ margin: 0, fontSize: 18 }}>Week of {nice(week[0])}</h2><span className="spacer" /><button className="btn small" disabled={back >= 4} onClick={() => { setBack(back + 1); set({ hours: {} }); }}>Earlier week</button><button className="btn small" disabled={back === 0} onClick={() => { setBack(back - 1); set({ hours: {} }); }}>Later week</button></div>
    {sent ? <p className="muted">You have sent this week. {STATE[sent.state][0]}.</p> : <>
      <div className="table-wrap"><table className="sheet"><thead><tr><th>Project</th>{week.map((d) => <th key={d}>{weekday(d)}</th>)}<th>Total</th></tr></thead><tbody>
        {projects.map(([id, label]) => <tr key={id}><th>{label}</th>{week.map((d) => <td key={d}><input type="number" min="0" max="16" step="0.5" aria-label={`${label}, ${weekday(d)}`} value={value(id, d)} onChange={(e) => set({ hours: { ...form.hours, [`${id}|${d}`]: e.target.value } })} /></td>)}<td className="num">{sum(week.map((d) => value(id, d)))}</td></tr>)}
        <tr><th>Total</th>{week.map((d) => <td key={d} className="num">{sum(projects.map(([id]) => value(id, d)))}</td>)}<td className="num"><b>{sum(lines.map((l) => l.hours))}</b></td></tr></tbody></table></div>
      {error && <div className="refusal small">{error}</div>}<button className="btn primary" style={{ marginTop: 12 }} disabled={busy || !lines.length} onClick={() => submit({ from: week[0], lines, hours: undefined })}>Send to my manager</button></>}</section>;
}

function Team({ team }: { team: any[] }) {
  return <section className="panel panel-pad"><div className="table-wrap"><table className="sheet rota"><thead><tr><th>Name</th>{team[0].days.map((d: any) => <th key={d.day}>{weekday(d.day)}</th>)}</tr></thead><tbody>
    {team.map((p) => <tr key={p.person_id}><th>{p.name}</th>{p.days.map((d: any) => <td key={d.day} className={`rota-${d.what}`}>{d.what === "work" ? d.shift : d.what === "leave" ? "Leave" : "Off"}{d.overtime > 0 && <span className="small"> +{d.overtime / 60}h</span>}</td>)}</tr>)}</tbody></table></div></section>;
}
