import { t as say } from "../languages";
import { useState } from "react";
import { Check, Lock } from "lucide-react";
import { api } from "../api";
import { useApp } from "../context";
import { usePoll } from "../hooks";

// One-to-ones: the next meeting with its agenda, what was agreed, and development goals. Private notes come back only to
// the person who wrote them.
const nice = (d: string) => new Date(`${d}T00:00:00`).toLocaleDateString("en-IN", { weekday: "long", day: "numeric", month: "long" });

export default function OneToOnes() {
  const [data, reload, error] = usePoll<any>("/api/one-to-ones", 6000);
  const [tab, setTab] = useState("talks");
  if (error) return <div className="refusal">{error}</div>;
  if (!data) return <div className="empty">Loading your one-to-ones…</div>;
  const send = async (path: string, body: any) => { try { await api.post(`/api/one-to-ones${path}`, body); reload(); return ""; } catch (e: any) { return e.message as string; } };
  const late = data.team.filter((t: any) => t.overdue).length;
  const tabs = [["talks", "Meetings"], ["growth", "My development"], ...(data.team.length ? [["team", `My team${late ? ` (${late} due)` : ""}`]] : [])];
  return (
    <>
      <div className="page-head"><h1>{say("One-to-ones")}</h1><p>Time to talk, and what you both agreed. Only the two of you can open a meeting, and none of it is used in reviews.</p></div>
      <div className="tabs" role="tablist">{tabs.map(([id, label]) => <button key={id} role="tab" aria-selected={tab === id} className={tab === id ? "active" : ""} onClick={() => setTab(id)}>{label}</button>)}</div>
      {tab === "talks" && <><Plan data={data} send={send} />{data.planned.map((m: any) => <Meeting key={m.id} m={m} data={data} send={send} />)}{data.held.slice(0, 6).map((m: any) => <Meeting key={m.id} m={m} data={data} send={send} />)}
        {!data.planned.length && !data.held.length && <div className="empty">No meetings yet. Plan the first one above.</div>}</>}
      {tab === "growth" && <><NewGoal send={send} />{data.goals.length ? data.goals.map((g: any) => <Goal key={g.id} g={g} send={send} />) : <div className="empty">No goals yet. What would you like to be better at?</div>}</>}
      {tab === "team" && <section className="panel"><table className="t"><thead><tr><th>Person</th><th>Last talked</th><th>Next</th><th>Development</th></tr></thead><tbody>{data.team.map((t: any) => (
        <tr key={t.person_id}><td><b>{t.name}</b></td><td>{t.since === null ? "Not yet" : t.since === 0 ? "Today" : `${t.since} days ago`} {t.overdue && <span className="tag rule">Due</span>}</td><td>{t.planned ? nice(t.planned) : <span className="muted">Not planned</span>}</td>
          <td>{t.goals.length ? t.goals.map((g: any) => <div key={g.id} className="row small"><span>{g.title}, {g.steps.filter((s: any) => s.done).length} of {g.steps.length} steps</span>{g.agreed_by ? <span className="tag ok">Agreed</span> : <button className="btn small" onClick={() => send(`/goals/${g.id}`, { what: "agree" })}>Agree</button>}</div>) : <span className="small muted">No goals yet</span>}</td></tr>))}</tbody></table></section>}
    </>
  );
}

function Plan({ data, send }: { data: any; send: (p: string, b: any) => Promise<string> }) {
  const [form, setForm] = useState({ person_id: data.manager ? "" : data.team[0]?.person_id || "", day: "", time: "10:00" });
  const [error, setError] = useState("");
  return (
    <section className="panel panel-pad time-fix"><div className="row" style={{ alignItems: "flex-end" }}>
      <label>With<select value={form.person_id} onChange={(e) => setForm({ ...form, person_id: e.target.value })}>{data.manager && <option value="">{data.manager}, my manager</option>}{data.team.map((t: any) => <option key={t.person_id} value={t.person_id}>{t.name}</option>)}</select></label>
      <label>Day<input type="date" min={data.today} value={form.day} onChange={(e) => setForm({ ...form, day: e.target.value })} /></label><label>Time<input type="time" value={form.time} onChange={(e) => setForm({ ...form, time: e.target.value })} /></label>
      <button className="btn primary" disabled={!form.day} onClick={async () => setError(await send("", form))}>Plan it</button></div>{error && <div className="refusal small" style={{ marginTop: 10 }}>{error}</div>}</section>
  );
}

const PARTS: [string, string, string][] = [["point", "To talk about", "Add something to talk about"], ["action", "What we agreed", "Add an action, with a name"], ["note", "My notes", "Only you can see this"]];

function Meeting({ m, data, send }: { m: any; data: any; send: (p: string, b: any) => Promise<string> }) {
  const { go } = useApp();
  const [text, setText] = useState<Record<string, string>>({});
  const [error, setError] = useState("");
  const add = async (what: string, words = text[what]) => { if (!words?.trim()) return; const problem = await send(`/${m.id}`, { what, text: words }); setError(problem); if (!problem) setText({ ...text, [what]: "" }); };
  const simple = async (body: any) => setError(await send(`/${m.id}`, body));
  return (
    <section className={`panel panel-pad talk ${m.state}`}>
      <div className="row"><div><h2 style={{ margin: 0 }}>{m.with}</h2><div className="small muted">{nice(m.day)} at {m.time}</div></div><span className="spacer" />{m.state === "held" ? <span className="tag ok">Held</span> : <><button className="btn small ghost" onClick={() => simple({ what: "cancel" })}>Cancel</button>{m.day <= data.today && <button className="btn small" onClick={() => simple({ what: "held" })}>We have talked</button>}</>}</div>
      <div className="talk-parts">{PARTS.map(([kind, title, hint]) => <div key={kind}><h3>{title} {kind === "note" && <Lock size={13} aria-label="Private" />}</h3>
        {m.lines.filter((l: any) => l.kind === kind).map((l: any) => kind === "action"
          ? <label key={l.id} className="talk-line"><input type="checkbox" checked={l.done} onChange={() => simple({ what: "tick", line: l.id })} /><span className={l.done ? "muted" : ""}>{l.text}</span></label>
          : <div key={l.id} className="talk-line"><span>{l.text}{kind === "point" && <span className="small muted"> {l.by}</span>}</span></div>)}
        {kind === "point" && m.state === "planned" && !m.lines.some((l: any) => l.kind === "point") && data.starters.slice(0, 2).map((q: string) => <button key={q} className="talk-idea" onClick={() => add("point", q)}>{q}</button>)}
        <div className="time-fix"><input aria-label={`${title}, meeting with ${m.with} on ${m.day}`} placeholder={hint} maxLength={500} value={text[kind] || ""} onChange={(e) => setText({ ...text, [kind]: e.target.value })} onKeyDown={(e) => e.key === "Enter" && add(kind)} onBlur={() => kind === "note" && add(kind)} /></div></div>)}</div>
      {error && <div className="refusal small" style={{ marginTop: 12 }}>{error} {error.includes("Speak up") && <button className="btn small" onClick={() => go("grievance")}>Open Speak up</button>}</div>}
    </section>
  );
}

function Goal({ g, send }: { g: any; send: (p: string, b: any) => Promise<string> }) {
  return (
    <section className="panel panel-pad talk"><div className="row"><div><h2 style={{ margin: 0 }}>{g.title}</h2>{g.why && <div className="small muted">{g.why}</div>}</div><span className="spacer" />
      {g.state === "done" ? <span className="tag ok">Done</span> : g.agreed_by ? <span className="tag ok">Agreed with {g.agreed_by}</span> : <span className="tag rule">Your manager has not agreed yet</span>}<button className="btn small ghost" onClick={() => send(`/goals/${g.id}`, { what: "drop" })}>Drop</button></div>
      <div className="goal-steps">{g.steps.map((s: any, i: number) => <button key={i} aria-pressed={s.done} className={s.done ? "done" : ""} onClick={() => send(`/goals/${g.id}`, { what: "step", step: i })}><i>{s.done && <Check size={13} aria-hidden />}</i>{s.text}</button>)}</div></section>
  );
}

function NewGoal({ send }: { send: (p: string, b: any) => Promise<string> }) {
  const empty = { title: "", why: "", steps: "" };
  const [form, setForm] = useState(empty);
  const [error, setError] = useState("");
  const add = async () => { const problem = await send("/goals", { ...form, steps: form.steps.split("\n") }); setError(problem); if (!problem) setForm(empty); };
  return (
    <section className="panel panel-pad stack time-fix"><label>What do you want to be better at?<input value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} /></label>
      <label>Why it matters to you<input value={form.why} onChange={(e) => setForm({ ...form, why: e.target.value })} /></label><label>Steps, one on each line<textarea rows={3} value={form.steps} onChange={(e) => setForm({ ...form, steps: e.target.value })} /></label>
      {error && <div className="refusal small">{error}</div>}<div><button className="btn primary" disabled={!form.title.trim() || !form.steps.trim()} onClick={add}>Add the goal</button></div></section>
  );
}
