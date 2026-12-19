import { useState } from "react";
import { Check } from "lucide-react";
import { api } from "../api";
import { useApp } from "../context";
import { usePoll } from "../hooks";

// New joiners. A joiner sees a countdown and a short list; HR sees everyone who is about to join and starts many at once.
const nice = (d: string) => new Date(`${d}T00:00:00`).toLocaleDateString("en-IN", { weekday: "long", day: "numeric", month: "long" });
const inDays = (n: number) => (n < 0 ? "Date has passed" : n === 0 ? "Today" : n === 1 ? "Tomorrow" : `In ${n} days`);

export default function Joiners() {
  const [data, reload, error] = usePoll<any>("/api/joiners", 6000);
  if (error) return <div className="refusal">{error}</div>;
  if (!data) return <div className="empty">Loading new joiners…</div>;
  return data.mine ? <Welcome me={data.mine} tasks={data.tasks} reload={reload} /> : <Office data={data} reload={reload} />;
}

function Welcome({ me, tasks, reload }: { me: any; tasks: any[]; reload: () => void }) {
  const [text, setText] = useState<Record<string, string>>({});
  const [error, setError] = useState("");
  const left = tasks.filter((t) => me.answers[t.id] === undefined).length;
  const send = async (id: string, answer = "") => { try { await api.post(`/api/joiners/me/${id}`, { answer }); setError(""); reload(); } catch (e: any) { setError(e.message); } };
  return (
    <>
      <section className="welcome"><div><h1>Welcome, {me.name.split(" ")[0]}</h1><p>You join as {me.role} on {nice(me.joins)}.{me.manager && ` ${me.manager} is your manager.`}{me.buddy && ` ${me.buddy} is your buddy.`}</p></div>
        <div className="welcome-days"><b>{Math.max(me.days, 0)}</b><span>{me.days === 1 ? "day to go" : "days to go"}</span></div></section>
      <section className="panel panel-pad" style={{ marginTop: 16 }}><h2 style={{ marginTop: 0 }}>{left ? `${left} ${left === 1 ? "thing" : "things"} to do before then` : "You are all set. See you soon."}</h2>
        <ol className="joiner-list">{tasks.map((t) => { const done = me.answers[t.id] !== undefined; return (
          <li key={t.id} className={done ? "done" : ""}><i>{done && <Check size={13} aria-label="Done" />}</i><div className="time-fix"><b>{t.title}</b><div className="small muted">{t.note}</div>
            {t.answer === "choice" ? <div className="row" role="group" aria-label={t.title}>{t.options.map((o: string) => <button key={o} aria-pressed={me.answers[t.id] === o} className={`btn small ${me.answers[t.id] === o ? "primary" : ""}`} onClick={() => send(t.id, o)}>{o}</button>)}</div>
              : t.answer === "text" ? <div className="row"><input aria-label={t.title} maxLength={300} value={text[t.id] ?? me.answers[t.id] ?? ""} onChange={(e) => setText({ ...text, [t.id]: e.target.value })} /><button className="btn small" onClick={() => send(t.id, text[t.id] ?? me.answers[t.id] ?? "")}>{done ? "Change" : "Save"}</button></div>
              : !done && <button className="btn small" onClick={() => send(t.id)}>I have read this</button>}</div></li>); })}</ol>
        {error && <div className="refusal small">{error}</div>}</section>
    </>
  );
}

function Office({ data, reload }: { data: any; reload: () => void }) {
  const { go, toast } = useApp();
  const [chosen, setChosen] = useState<string[]>([]);
  const [result, setResult] = useState<any>(null);
  const ready = data.joiners.filter((j: any) => !j.blocked).map((j: any) => j.person_id);
  const start = async () => { try { const r = await api.post<any>("/api/joiners/start", { people: chosen }); setResult(r); setChosen([]); reload(); } catch (e: any) { toast(e.message); } };
  return (
    <>
      <div className="page-head"><h1>New joiners</h1><p>People who said yes and have not started yet. Starting onboarding orders the laptop, access card, accounts and payroll set-up for each of them.</p></div>
      {result && <div className={result.left_out.length ? "refusal" : "notice"} style={{ marginBottom: 16 }}>{result.started.length > 0 && `Started for ${result.started.join(", ")}. `}{result.left_out.map((x: any) => `${x.name}: ${x.why}. `)}</div>}
      {!data.joiners.length ? <div className="empty">{data.can_start ? "Nobody is waiting to join." : "Nobody is joining your team soon."}</div> : <section className="panel">
        {data.can_start && <div className="panel-pad row"><button className="btn ghost" disabled={!ready.length} onClick={() => setChosen(chosen.length ? [] : ready.slice(0, data.most))}>{chosen.length ? "Clear" : `Choose everyone who is ready (${Math.min(ready.length, data.most)})`}</button><span className="spacer" />
          <button className="btn primary" disabled={!chosen.length} onClick={start}>{chosen.length ? `Start onboarding for ${chosen.length}` : "Start onboarding"}</button></div>}
        <div style={{ overflowX: "auto" }}><table className="t"><thead><tr>{data.can_start && <th />}<th>Person</th><th>Joins</th><th>Onboarding</th><th>Their own list</th><th>Hello</th></tr></thead><tbody>{data.joiners.map((j: any) => (
          <tr key={j.person_id}>{data.can_start && <td><input type="checkbox" aria-label={`Choose ${j.name}`} disabled={!!j.blocked} checked={chosen.includes(j.person_id)} onChange={(e) => setChosen(e.target.checked ? [...chosen, j.person_id] : chosen.filter((c) => c !== j.person_id))} /></td>}
            <td><b>{j.name}</b><div className="small muted">{j.role}</div></td><td>{inDays(j.days)}<div className="small muted">{nice(j.joins)}</div></td>
            <td>{j.run_id ? <button className="btn small ghost" onClick={() => go(`runs/${j.run_id}`)}>{j.done} of {j.steps} steps done</button> : <span className="small muted">{j.blocked ? j.blocked : "Not started"}</span>}{j.with_people > 0 && <span className="tag rule">{j.with_people} with a person</span>}</td>
            <td>{Object.keys(j.answers).length} of {data.tasks.length}{j.answers.shirt && <div className="small muted">T-shirt {j.answers.shirt}</div>}</td><td className="small">{j.answers.hello}</td></tr>))}</tbody></table></div></section>}
    </>
  );
}
