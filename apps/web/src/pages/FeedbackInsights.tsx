import { t as say } from "../languages";
import { useState } from "react";
import { Send } from "lucide-react";
import { api } from "../api";
import { usePoll } from "../hooks";
import { Board } from "./SpeakUp";

// Feedback insights (HR): themes from anonymous feedback over time and by department, only for groups of k_min or
// more. Replies go to receipt codes; "You said, we did" is shown to everyone.

const input = { border: "1px solid var(--line)", borderRadius: "var(--r-sm)", padding: "6px 8px", background: "var(--surface)" };

export default function FeedbackInsights() {
  const [months, setMonths] = useState(6);
  const [department, setDepartment] = useState("");
  const [data, reload, error] = usePoll<any>(`/api/grievance/insights?months=${months}${department ? `&department=${department}` : ""}`, 0);
  if (error) return <div className="refusal">{error} <button className="btn small" onClick={() => setDepartment("")}>Show everyone</button></div>;
  if (!data) return <div className="empty">Grouping feedback…</div>;
  return (
    <>
      <div className="page-head">
        <h1>{say("Feedback insights")}</h1>
        <p>Themes from anonymous feedback. A theme, a quote or a filter shows only when at least {data.k_min} entries share it, so nothing points at a person. Rules from {data.policy}.</p>
      </div>
      <div className="row" style={{ gap: 8, marginBottom: 12, flexWrap: "wrap" }}>
        {[3, 6, 12].map((m) => <button key={m} className={`btn small ${months === m ? "primary" : ""}`} onClick={() => setMonths(m)}>Last {m} months</button>)}
        <select style={input} value={department} onChange={(e) => setDepartment(e.target.value)}>
          <option value="">All departments</option>
          {data.filters.departments.map((d: any) => <option key={d.id} value={d.id}>{d.name} ({d.entries})</option>)}
        </select>
        <span className="small muted">Only departments with {data.k_min} or more entries can be picked.</span>
      </div>
      <div className="split main-first">
        <div className="stack" style={{ gap: 16 }}>
          <section className="panel panel-pad small">
            <b>{data.total}</b> entries from {data.from} to {data.to}.
            {data.hidden.themes > 0 && <> {data.hidden.entries} entries in {data.hidden.themes} {data.hidden.themes === 1 ? "theme" : "themes"} raised by fewer than {data.k_min} people are not shown.</>}
          </section>
          {data.themes.map((t: any) => <Theme key={t.theme} t={t} />)}
          {!data.themes.length && <div className="empty">No theme has reached {data.k_min} entries in this period yet.</div>}
        </div>
        <div className="stack" style={{ gap: 16 }}>
          <PostAction themes={data.themes} onDone={reload} />
          <Board actions={data.actions} />
          <Replies replies={data.replies} onDone={reload} />
        </div>
      </div>
    </>
  );
}

function Theme({ t }: { t: any }) {
  const max = Math.max(1, ...t.over_time.map((m: any) => m.count || 0));
  return (
    <section className="panel panel-pad stack" style={{ gap: 8 }}>
      <div className="row"><h2 style={{ margin: 0 }}>{t.label}</h2><span className="spacer" /><b>{t.count}</b><span className="small muted">&nbsp;entries · mostly {t.mood}</span></div>
      <div className="row" style={{ gap: 10, alignItems: "flex-end" }}>
        {t.over_time.map((m: any) => (
          <div key={m.month} className="stack small" style={{ alignItems: "center", gap: 2, width: 70 }}>
            <span>{m.count === null ? "too few" : m.count}</span>
            <div style={{ height: 40 * ((m.count || 0) / max) + 2, width: 26, background: m.count === null ? "var(--line)" : "var(--ink-2)" }} />
            <span className="muted">{m.label}</span>
          </div>
        ))}
      </div>
      {t.by_department.length > 0 && <div className="small">By department: {t.by_department.map((d: any) => `${d.name} ${d.count}`).join(" · ")}</div>}
      {t.quotes.map((q: string, i: number) => <div key={i} className="small muted">"{q}"</div>)}
    </section>
  );
}

function PostAction({ themes, onDone }: { themes: any[]; onDone: () => void }) {
  const [theme, setTheme] = useState(themes[0]?.theme || "");
  const [note, setNote] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  async function post() {
    try { await api.post("/api/grievance/actions", { theme, note, idempotency_key: `act-${theme}-${note}` }); setNote(""); setMsg("Posted for everyone."); onDone(); }
    catch (e: any) { setMsg(e.message); }
  }
  return (
    <section className="panel panel-pad stack" style={{ gap: 8 }}>
      <h2 style={{ margin: 0 }}>Post "You said, we did"</h2>
      <select style={input} value={theme} onChange={(e) => setTheme(e.target.value)}>
        {themes.map((t) => <option key={t.theme} value={t.theme}>{t.label}</option>)}
      </select>
      <input style={input} value={note} placeholder="What changed because of this feedback" onChange={(e) => setNote(e.target.value)} />
      <div><button className="btn primary" disabled={!theme || !note.trim()} onClick={post}><Send size={14} /> Post</button></div>
      {msg && <div className="small muted">{msg}</div>}
    </section>
  );
}

function Replies({ replies, onDone }: { replies: any[]; onDone: () => void }) {
  const [draft, setDraft] = useState<Record<string, string>>({});
  async function send(id: string) {
    await api.post(`/api/grievance/replies/${id}`, { reply: draft[id] }); onDone();
  }
  return (
    <section className="panel panel-pad stack" style={{ gap: 8 }}>
      <h2 style={{ margin: 0 }}>Asked for a reply</h2>
      <span className="small muted">The writer reads your reply with their receipt code. You see the words only: no name, day or department.</span>
      {replies.map((r) => (
        <div key={r.id} className="stack small" style={{ gap: 4 }}>
          <span>"{r.text}" {r.theme && <span className="tag">{r.theme}</span>}</span>
          {r.reply ? <span className="muted">You replied: {r.reply}</span> : (
            <div className="row" style={{ gap: 6 }}>
              <input style={{ ...input, flex: 1 }} value={draft[r.id] || ""} onChange={(e) => setDraft({ ...draft, [r.id]: e.target.value })} placeholder="Your reply" />
              <button className="btn small" disabled={!(draft[r.id] || "").trim()} onClick={() => send(r.id)}>Reply</button>
            </div>
          )}
        </div>
      ))}
      {!replies.length && <div className="small muted">Nobody has asked for a reply.</div>}
    </section>
  );
}
