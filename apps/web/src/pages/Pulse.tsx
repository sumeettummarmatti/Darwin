import { t as say } from "../languages";
import { Fragment, useState } from "react";
import { Plus, Send } from "lucide-react";
import { api } from "../api";
import { usePoll } from "../hooks";

// Pulse surveys: a few 1–5 questions and one comment. Answers are stored without your name; results appear only
// when enough people have answered. HR creates surveys for a department or a company (legal entity).

const input = { border: "1px solid var(--line)", borderRadius: "var(--r-sm)", padding: "6px 8px", background: "var(--surface)" };

export default function Pulse() {
  const [data, reload, error] = usePoll<any>("/api/pulse", 0);
  if (error) return <div className="refusal">{error}</div>;
  if (!data) return <div className="empty">Loading surveys…</div>;
  return (
    <>
      <div className="page-head">
        <h1>{say("Pulse surveys")}</h1>
        <p>Short surveys, answered once. Your answers are kept without your name, and results show only for groups of 5 or more. Rules from {data.policy}.</p>
      </div>
      <div className="stack" style={{ gap: 16 }}>
        {data.for_me.map((s: any) => <Answer key={s.id} s={s} onDone={reload} />)}
        {!data.for_me.length && <section className="panel panel-pad small muted">No survey is open for your team right now. You'll see it here when HR starts one.</section>}
        {data.may_run && <><Create data={data} onDone={reload} /><Groups onMade={reload} /><AllSurveys surveys={data.all} /></>}
      </div>
    </>
  );
}

function Answer({ s, onDone }: { s: any; onDone: () => void }) {
  const [answers, setAnswers] = useState<number[]>(s.questions.map(() => 0));
  const [comment, setComment] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  async function send() {
    try { const r = await api.post(`/api/pulse/surveys/${s.id}/answer`, { answers, comment }); setMsg(r.message); onDone(); }
    catch (e: any) { setMsg(e.message); }
  }
  return (
    <section className="panel panel-pad stack" style={{ gap: 10 }}>
      <div className="row"><h2 style={{ margin: 0 }}>{s.title}</h2><span className="spacer" /><span className="small muted">for {s.audience} · open until {s.closes_on}</span></div>
      {s.answered ? <div className="notice small">You have answered this survey. Thank you.</div> : (
        <>
          {s.questions.map((q: string, i: number) => (
            <div key={i} className="stack small" style={{ gap: 4 }}>
              <span>{q}</span>
              <div className="row" style={{ gap: 4 }}>
                <span className="muted">Disagree</span>
                {[1, 2, 3, 4, 5].map((v) => (
                  <button key={v} className={`btn small ${answers[i] === v ? "primary" : ""}`} onClick={() => setAnswers(answers.map((a, j) => (j === i ? v : a)))}>{v}</button>
                ))}
                <span className="muted">Agree</span>
              </div>
            </div>
          ))}
          <input style={input} value={comment} placeholder={s.comment_prompt} onChange={(e) => setComment(e.target.value)} />
          <div><button className="btn primary" disabled={answers.some((a) => !a)} onClick={send}><Send size={14} /> Send answers</button></div>
        </>
      )}
      {msg && <div className="small muted">{msg}</div>}
    </section>
  );
}

function Create({ data, onDone }: { data: any; onDone: () => void }) {
  const [title, setTitle] = useState("");
  const [audience, setAudience] = useState(`${data.audiences[0]?.kind}:${data.audiences[0]?.id}`);
  const [questions, setQuestions] = useState<string[]>([""]);
  const [frequency, setFrequency] = useState("monthly");
  const [key, setKey] = useState(`pls-${Date.now()}`);
  const [bank] = usePoll<any>("/api/engagement", 0);
  const [msg, setMsg] = useState<string | null>(null);
  async function create() {
    const [audience_kind, audience_id] = audience.split(":");
    try {
      await api.post("/api/pulse/surveys", { title, audience_kind, audience_id, questions, frequency, idempotency_key: key });
      setMsg("Survey started."); setTitle(""); setQuestions([""]); setKey(`pls-${Date.now()}`); onDone();
    } catch (e: any) { setMsg(e.message); }
  }
  return (
    <section className="panel panel-pad stack" style={{ gap: 8 }}>
      <h2 style={{ margin: 0 }}>Start a survey</h2>
      <input style={input} value={title} placeholder="Title, e.g. January pulse" onChange={(e) => setTitle(e.target.value)} />
      <div className="row" style={{ gap: 8 }}>
        <select style={input} value={audience} onChange={(e) => setAudience(e.target.value)}>
          {data.audiences.map((a: any) => <option key={`${a.kind}:${a.id}`} value={`${a.kind}:${a.id}`}>{a.name} ({a.kind === "entity" ? "company" : a.kind})</option>)}
        </select>
        <select style={input} value={frequency} onChange={(e) => setFrequency(e.target.value)}>
          {Object.entries(data.limits.frequencies).map(([c, l]: any) => <option key={c} value={c}>{l}</option>)}
        </select>
      </div>
      {questions.map((q, i) => (
        <input key={i} style={input} list="question-bank" value={q} placeholder={`Question ${i + 1} (answered 1–5)`} onChange={(e) => setQuestions(questions.map((x, j) => (j === i ? e.target.value : x)))} />
      ))}
      <datalist id="question-bank">{(bank?.all_themes || []).flatMap((t: any) => t.questions.map((q: string) => <option key={q} value={q}>{t.label}</option>))}</datalist>
      <div className="small muted">Pick a suggested question to have it count on the Engagement page. Your own questions show only in this survey.</div>
      <div className="row" style={{ gap: 6 }}>
        {questions.length < data.limits.max_questions && <button className="btn small" onClick={() => setQuestions([...questions, ""])}><Plus size={13} /> Add a question</button>}
        <span className="small muted">Up to {data.limits.max_questions} questions plus one open comment.</span>
      </div>
      <div><button className="btn primary" disabled={!title.trim() || questions.every((q) => !q.trim())} onClick={create}>Start survey</button></div>
      {msg && <div className="small muted">{msg}</div>}
    </section>
  );
}

// A group is a rule, not a list, so people join and leave it as they move.
function Groups({ onMade }: { onMade: () => void }) {
  const [d, reload, error] = usePoll<any>("/api/people-groups", 0);
  const [name, setName] = useState("");
  const [chosen, setChosen] = useState<Record<string, string[]>>({});
  const [covers, setCovers] = useState<any>(null);
  const [msg, setMsg] = useState("");
  if (!d) return error ? <div className="refusal small">{error}</div> : null;
  const picked = Object.values(chosen).some((c) => c.length);
  const pick = async (part: string, id: string) => {
    const now = chosen[part] || [], next = { ...chosen, [part]: now.includes(id) ? now.filter((x) => x !== id) : [...now, id] };
    setChosen(next); setMsg("");
    try { setCovers(Object.values(next).some((c) => c.length) ? await api.post("/api/people-groups/count", { made_from: next }) : null); } catch (e: any) { setMsg(e.message); }
  };
  const make = async () => { try { await api.post("/api/people-groups", { name, made_from: chosen }); setName(""); setChosen({}); setCovers(null); setMsg("Group made. You can now choose it above."); reload(); onMade(); } catch (e: any) { setMsg(e.message); } };
  return <section className="panel panel-pad stack" style={{ gap: 10 }}><h2 style={{ margin: 0 }}>Groups of people</h2>
    <p className="small muted" style={{ margin: 0 }}>Choose who a survey is for by department, office and grade. People join and leave a group as they move.</p>
    {!!d.groups.length && <table className="t"><thead><tr><th>Group</th><th>Who is in it</th><th className="num">People now</th><th>Made by</th></tr></thead><tbody>{d.groups.map((g: any) => <tr key={g.id}><td>{g.name}</td><td>{g.who}</td><td className="num">{g.people}</td><td>{g.by}</td></tr>)}</tbody></table>}
    {d.parts.map((p: any) => <div key={p.id} className="row" style={{ gap: 6, flexWrap: "wrap" }}><b className="small" style={{ width: 90 }}>{p.label}</b>{p.choices.map((c: any) => <button key={c.id} className="btn small" aria-pressed={(chosen[p.id] || []).includes(c.id)} style={(chosen[p.id] || []).includes(c.id) ? { background: "var(--ink)", color: "var(--surface)" } : undefined} onClick={() => pick(p.id, c.id)}>{c.name}</button>)}</div>)}
    {covers && <div className="small">{covers.people ? `${covers.people} people today.` : `Too few. A group needs at least ${covers.fewest_people} people.`}</div>}
    <div className="row" style={{ gap: 8 }}><input style={input} value={name} placeholder="Name, e.g. Bengaluru engineers" aria-label="Group name" onChange={(e) => setName(e.target.value)} /><button className="btn" disabled={!name.trim() || !picked || !covers?.people} onClick={make}>Make the group</button></div>
    {msg && <div className="small muted">{msg}</div>}</section>;
}

function AllSurveys({ surveys }: { surveys: any[] }) {
  const [open, setOpen] = useState<string | null>(null);
  return (
    <section className="panel">
      <div className="panel-pad"><h2 style={{ margin: 0 }}>All surveys</h2></div>
      <table className="t">
        <thead><tr><th>Survey</th><th>Group</th><th>Responses</th><th></th></tr></thead>
        <tbody>
          {surveys.map((s) => (
            <Fragment key={s.id}>
              <tr>
                <td><b>{s.title}</b><div className="small muted">{s.opens_on} to {s.closes_on} · {s.open ? "open" : "closed"}</div></td>
                <td>{s.audience}</td>
                <td>{s.responses}{!s.show_results && <div className="small muted">{s.responses_needed} more needed before results show</div>}</td>
                <td><button className="btn small" onClick={() => setOpen(open === s.id ? null : s.id)}>{open === s.id ? "Hide" : "Results"}</button></td>
              </tr>
              {open === s.id && <tr><td colSpan={4}><Results id={s.id} /></td></tr>}
            </Fragment>
          ))}
          {!surveys.length && <tr><td colSpan={4} className="empty">No surveys yet. Use "Start a survey" above.</td></tr>}
        </tbody>
      </table>
    </section>
  );
}

function Results({ id }: { id: string }) {
  const [r, , error] = usePoll<any>(`/api/pulse/surveys/${id}/results`, 0);
  if (error) return <div className="refusal small">{error}</div>;
  if (!r) return <div className="small muted">Loading…</div>;
  if (!r.show_results) return <div className="notice small">{r.responses} of {r.k_min} responses so far. {r.responses_needed} more needed before results show.</div>;
  return (
    <div className="stack small" style={{ gap: 8 }}>
      {r.questions_results.map((q: any, i: number) => (
        <div key={i} className="row" style={{ gap: 10 }}>
          <span style={{ flex: 1 }}>{q.question}</span><b>{q.average}</b>
          <span className="muted">{q.distribution.map((d: any) => `${d.score}: ${d.count}`).join("  ")}</span>
        </div>
      ))}
      <div><b>Comment themes (grouped by AI, no quotes):</b> {r.comment_themes.themes.map((t: any) => `${t.label} (${t.count})`).join(" · ") || "no comments"}</div>
    </div>
  );
}
