import { t as say } from "../languages";
import { useState } from "react";
import { Check, Lock } from "lucide-react";
import { api } from "../api";
import { useApp } from "../context";
import { usePoll } from "../hooks";

// Journeys: dated tasks for a person, their manager and HR, drawn as a trail. The server decides who sees and ticks what.
const STATE: Record<string, [string, string]> = { on_track: ["On track", "ok"], late: ["Something is late", "seal"], done: ["Finished", "ok"], stopped: ["Stopped", ""] };
const OWNER: Record<string, string> = { person: "Them", manager: "Their manager", hr: "HR" };
const nice = (d: string) => new Date(`${d}T00:00:00`).toLocaleDateString("en-IN", { day: "numeric", month: "short" });

export default function Journeys() {
  const { toast } = useApp();
  const [data, reload, error] = usePoll<any>("/api/journeys", 8000);
  const [tab, setTab] = useState("mine");
  if (error) return <div className="refusal">{error}</div>;
  if (!data) return <div className="empty">Loading journeys…</div>;
  const act = async (path: string, done: string) => { try { await api.post(path, {}); toast(done); } catch (e: any) { toast(e.message); } reload(); };
  const tabs = [["mine", "My journeys"], ...(data.team ? [["team", `People I look after (${data.numbers.live})`]] : []), ["start", "Start one"]];
  return (
    <>
      <div className="page-head"><h1>{say("Journeys")}</h1><p>Short plans for the moments that matter: a new job, a new team, a new child. Everyone sees what is next and whose turn it is.</p></div>
      <div className="tabs" role="tablist">{tabs.map(([id, label]) => <button key={id} role="tab" aria-selected={tab === id} className={tab === id ? "active" : ""} onClick={() => setTab(id)}>{label}</button>)}</div>
      {tab === "mine" && (data.mine.length ? data.mine.map((j: any) => <Trail key={j.id} j={j} act={act} mine />) : <div className="empty">You are not on a journey. You can start one yourself.</div>)}
      {tab === "team" && <>
        <p className="small muted">{data.numbers.late ? `${data.numbers.late} running late. ` : "Nothing is late. "}{data.numbers.without > 0 && `${data.numbers.without} of your reports are not on a journey you can see. `}Private journeys stay between the person and HR.</p>
        {data.waiting.length > 0 && <section className="panel"><h2 className="panel-pad" style={{ margin: 0 }}>Waiting for you</h2><table className="t"><tbody>{data.waiting.map((t: any) => <tr key={t.journey + t.task_id}><td><b>{t.title}</b><div className="small muted">{t.person}, {t.label}</div></td><td>{nice(t.due)} {t.late && <span className="tag seal">Late</span>}</td><td className="num"><button className="btn small" onClick={() => act(`/api/journeys/${t.journey}/tasks/${t.task_id}`, "Done.")}>Mark as done</button></td></tr>)}</tbody></table></section>}
        {data.team.length ? data.team.map((j: any) => <Trail key={j.id} j={j} act={act} />) : <div className="empty">Nobody is on a journey yet.</div>}</>}
      {tab === "start" && <Start data={data} onDone={(own) => { setTab(own ? "mine" : "team"); reload(); }} />}
    </>
  );
}

function Trail({ j, act, mine }: { j: any; act: (p: string, d: string) => void; mine?: boolean }) {
  const { go } = useApp();
  const next = j.tasks.find((t: any) => !t.done_at);
  const live = j.state === "on_track" || j.state === "late";
  return (
    <section className="panel panel-pad journey">
      <div className="row"><div><h2 style={{ margin: 0 }}>{mine ? j.label : j.name}</h2><div className="small muted">{mine ? j.about : j.label}. Started {nice(j.start)}, {j.done} of {j.tasks.length} done</div></div><span className="spacer" />
        {j.private && <span className="tag"><Lock size={12} aria-hidden /> Only {mine ? "you" : "them"} and HR</span>}<span className={`tag ${STATE[j.state][1]}`}>{STATE[j.state][0]}</span>
        {live && (j.started_by === "person" ? mine : !mine) && <button className="btn small ghost" onClick={() => act(`/api/journeys/${j.id}/stop`, "Stopped.")}>Stop</button>}</div>
      <div className="leave-bar" role="img" aria-label={`${j.done} of ${j.tasks.length} tasks done`}><i style={{ width: `${(100 * j.done) / j.tasks.length}%` }} /></div>
      <ol className="trail">{j.tasks.map((t: any) => (
        <li key={t.task_id} className={`${t.done_at ? "done" : ""} ${t.late ? "late" : ""} ${live && t === next ? "next" : ""}`}><i>{t.done_at && <Check size={13} aria-label="Done" />}</i><b>{t.title}</b>
          <span className="small muted">{t.done_at ? `${t.done_by}, ${nice(t.done_at.slice(0, 10))}` : `${mine && t.who === "person" ? "You" : mine && t.who === "manager" ? "Your manager" : OWNER[t.who]}, by ${nice(t.due)}`}</span>
          {live && t.yours && !t.done_at && <span className="row">{t.page && mine && <button className="btn small" onClick={() => go(t.page)}>Go there</button>}<button className="btn small ghost" onClick={() => act(`/api/journeys/${j.id}/tasks/${t.task_id}`, "Done.")}>Mark as done</button></span>}</li>))}</ol>
      {mine && live && <div className="row" style={{ alignItems: "flex-start" }}><Questions list={j.questions} /><span className="spacer" /><button className="btn small ghost" onClick={() => go("tickets")}>Ask HR for help</button></div>}
    </section>
  );
}

function Start({ data, onDone }: { data: any; onDone: (own: boolean) => void }) {
  const { toast } = useApp();
  const [form, setForm] = useState({ person_id: data.me || data.people[0]?.id || "", template: data.templates[0].id, start: data.today });
  const [error, setError] = useState("");
  const own = form.person_id === data.me, options = data.templates.filter((t: any) => own || !t.private);
  const chosen = options.find((t: any) => t.id === form.template) || options[0];
  const send = async () => { try { await api.post("/api/journeys", { ...form, template: chosen.id }); toast("Started."); onDone(own); } catch (e: any) { setError(e.message); } };
  const kinds = [...new Set(options.map((t: any) => t.kind))] as string[];
  const length = (t: any) => Math.max(...t.tasks.map((x: any) => x.day));
  return (
    <div className="stack" style={{ gap: 16 }}>
      <div className="row time-fix"><label>For<select value={form.person_id} onChange={(e) => setForm({ ...form, person_id: e.target.value })}>{data.me && <option value={data.me}>Myself</option>}{data.people.map((p: any) => <option key={p.id} value={p.id}>{p.name}</option>)}</select></label></div>
      {kinds.map((kind) => <section key={kind}><h2 style={{ margin: "0 0 10px" }}>{kind === "Work" ? "At work" : "In life"}</h2><div className="journey-cards">{options.filter((t: any) => t.kind === kind).map((t: any) => (
        <button key={t.id} className={`journey-card ${kind.toLowerCase()}`} aria-pressed={t.id === chosen.id} onClick={() => setForm({ ...form, template: t.id })}><b>{t.label}</b><span>{t.about}</span><span className="small">{t.tasks.length} tasks in {length(t)} days{t.private && ", private"}</span></button>))}</div></section>)}
      <div className="split main-first"><section className="panel panel-pad"><h2 style={{ marginTop: 0 }}>{chosen.label}</h2><p className="muted">{chosen.about}</p>
        <table className="t"><tbody>{chosen.tasks.map((t: any) => <tr key={t.id}><td className="num">Day {t.day}</td><td>{t.title}</td><td className="small muted">{own && t.who === "person" ? "You" : own && t.who === "manager" ? "Your manager" : OWNER[t.who]}</td></tr>)}</tbody></table><Questions list={chosen.questions} /></section>
        <section className="panel panel-pad stack time-fix"><label>Starts on<input type="date" value={form.start} onChange={(e) => setForm({ ...form, start: e.target.value })} /></label>
          {chosen.private && <p className="small" style={{ margin: 0 }}><Lock size={12} aria-hidden /> Only you and HR will see this. Your manager will not be told.</p>}
          {error && <div className="refusal small">{error}</div>}<div><button className="btn primary" onClick={send}>Start the journey</button></div></section></div>
    </div>
  );
}

function Questions({ list }: { list: { q: string; a: string }[] }) {
  return <div className="stack" style={{ gap: 4, marginTop: 14 }}><b>Common questions</b>{list.map((x) => <details key={x.q} className="small"><summary>{x.q}</summary><p style={{ margin: "4px 0 6px 14px" }}>{x.a}</p></details>)}</div>;
}
