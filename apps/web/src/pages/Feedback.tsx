import { useState } from "react";
import { api } from "../api";
import { useApp } from "../context";
import { usePoll } from "../hooks";

// Feedback for a review: name colleagues, answer for a colleague, and (for managers) agree the names and read the answers.
const STATE: Record<string, [string, string]> = { named: ["Waiting for the manager to agree", "warn"], agreed: ["Asked", ""], given: ["Answered", "ok"], cannot: ["Could not say", ""] };

export default function Feedback() {
  const { toast } = useApp();
  const [data, reload, failed] = usePoll<any>("/api/feedback", 6000);
  if (failed) return <div className="refusal">{failed}</div>;
  if (!data) return <div className="empty">Loading feedback…</div>;
  const send = async (path: string, body: any) => { try { await api.post(path, body); reload(); return ""; } catch (e: any) { return e.message as string; } };
  const quick = async (path: string, body: any) => { const problem = await send(path, body); if (problem) toast(problem); };
  return <div className="stack" style={{ gap: 16 }}>
    {data.to_write.map((a: any) => <WriteOne key={a.id} ask={a} limits={data.limits} send={send} />)}
    {data.mine && <section className="panel panel-pad stack"><div><h2 style={{ margin: 0 }}>Who gives feedback on you</h2><p className="small muted" style={{ margin: "4px 0 0" }}>Name people who saw your work this year. Your manager agrees the list. You see who answered, not what they wrote.</p></div>
      <Asks sheet={data.mine} quick={quick} /></section>}
    {!data.mine && <section className="panel panel-pad small muted">You can name people here once you have sent your goals for this year.</section>}
    {data.team.map((t: any) => <section key={t.person_id} className="panel panel-pad stack"><h2 style={{ margin: 0 }}>Feedback on {t.name}</h2><Asks sheet={t} quick={quick} manager /></section>)}
  </div>;
}

function Asks({ sheet, quick, manager }: { sheet: any; quick: (p: string, b: any) => void; manager?: boolean }) {
  const [who, setWho] = useState("");
  const add = () => { quick("/api/feedback", { about: sheet.person_id, giver: who }); setWho(""); };
  return <>
    {sheet.asks.map((a: any) => <div key={a.id} className="fb-ask"><div className="row"><div><b>{a.name}</b><div className="small muted">{a.relation}</div></div><span className="spacer" />
      <span className={`tag ${a.late ? "warn" : STATE[a.state][1]}`}>{a.late ? "Not answered in a week" : STATE[a.state][0]}</span>
      {sheet.open && manager && a.state === "named" && <button className="btn small primary" onClick={() => quick(`/api/feedback/${a.id}`, { what: "agree" })}>Agree</button>}
      {sheet.open && (a.state === "named" || (manager && a.state === "agreed")) && <button className="btn small ghost" aria-label={`Remove ${a.name}`} onClick={() => quick(`/api/feedback/${a.id}`, { what: "remove" })}>Remove</button>}</div>
      {a.text && <p className="fb-words">{a.text}</p>}</div>)}
    {!sheet.asks.length && <p className="small muted" style={{ margin: 0 }}>Nobody has been named yet.</p>}
    {sheet.open ? <div className="row time-fix"><select aria-label={`A colleague to give feedback on ${sheet.name}`} value={who} onChange={(e) => setWho(e.target.value)} style={{ flex: 1 }}><option value="">Choose a colleague</option>{sheet.people.map((p: any) => <option key={p.id} value={p.id}>{p.name}{p.title ? `, ${p.title}` : ""}</option>)}</select><button className="btn" disabled={!who} onClick={add}>{manager ? "Ask them" : "Add name"}</button></div>
      : <p className="small muted" style={{ margin: 0 }}>Feedback for this review is closed.</p>}
    {sheet.open && !sheet.enough && <p className="small muted" style={{ margin: 0 }}>Two or more people give a fairer picture.</p>}
  </>;
}

function WriteOne({ ask, limits, send }: { ask: any; limits: any; send: (p: string, b: any) => Promise<string> }) {
  const { go, toast } = useApp();
  const [text, setText] = useState("");
  const [error, setError] = useState("");
  const answer = async (body: any, done: string) => { const problem = await send(`/api/feedback/${ask.id}`, body); setError(problem); if (!problem) toast(done); };
  return <section className="panel panel-pad stack"><div><h2 style={{ margin: 0 }}>Your feedback on {ask.about}</h2><p className="small muted" style={{ margin: "4px 0 0" }}>What did they do well, and what would help them? Give an example. Their manager sees your name and your words. {ask.about.split(" ")[0]} does not see your words here.</p></div>
    <textarea rows={4} maxLength={limits.longest} aria-label={`Feedback on ${ask.about}`} value={text} onChange={(e) => setText(e.target.value)} />
    {error && <div className="refusal small">{error} {error.includes("Speak up") && <button className="btn small" onClick={() => go("grievance")}>Open Speak up</button>}</div>}
    <div className="row"><button className="btn primary" disabled={text.trim().length < limits.shortest} onClick={() => answer({ what: "give", text }, "Feedback sent to their manager.")}>Send feedback</button><button className="btn ghost" onClick={() => answer({ what: "cannot" }, "Thanks for saying so.")}>I cannot say</button></div></section>;
}
