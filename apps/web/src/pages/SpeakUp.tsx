import { t as say } from "../languages";
import { useState } from "react";
import { Lock, MessageCircle, Search, Send } from "lucide-react";
import { api } from "../api";
import { usePoll } from "../hooks";

// Speak up: anonymous workplace feedback, and private doors for sensitive matters. Sensitive matters go to the
// right person as written and are never read by AI. General feedback is stored without your name and grouped
// into themes; HR sees a theme only when enough people raise it.

const input = { border: "1px solid var(--line)", borderRadius: "var(--r-sm)", padding: "6px 8px", background: "var(--surface)", width: "100%" };
const newKey = () => {
  const bytes = new Uint8Array(16);
  crypto.getRandomValues(bytes);
  return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
};

export default function SpeakUp() {
  const [data, , error] = usePoll<any>("/api/grievance", 0);
  if (error) return <div className="refusal">{error}</div>;
  if (!data) return <div className="empty">Loading…</div>;
  return (
    <>
      <div className="page-head">
        <h1>{say("Speak up")}</h1>
        <p>Tell us what would make work better. You choose how it travels: anonymous feedback, or privately to the one person who handles serious matters.</p>
      </div>
      <div className="split main-first">
        <Submit data={data} />
        <div className="stack" style={{ gap: 16 }}>
          <CheckReceipt />
          <Board actions={data.actions} />
        </div>
      </div>
    </>
  );
}

function Submit({ data }: { data: any }) {
  const [category, setCategory] = useState("general");
  const [text, setText] = useState("");
  const [wantsReply, setWantsReply] = useState(false);
  const [key, setKey] = useState(newKey());
  const [out, setOut] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const cat = data.categories.find((c: any) => c.code === category);
  async function send() {
    setBusy(true); setErr(null);
    try {
      const r = await api.post("/api/grievance/submit", { category, text, wants_reply: wantsReply, idempotency_key: key });
      setOut(r); setText(""); setKey(newKey());
    } catch (e: any) {
      setErr(e.message);
      if (e.why?.suggested_category) setCategory(e.why.suggested_category);
    } finally { setBusy(false); }
  }
  return (
    <section className="panel panel-pad stack" style={{ gap: 10 }}>
      <h2 style={{ margin: 0 }}>What is it about?</h2>
      {data.categories.map((c: any) => (
        <label key={c.code} className="row small" style={{ gap: 8, alignItems: "flex-start", flexWrap: "nowrap" }}>
          <input type="radio" checked={category === c.code} onChange={() => { setCategory(c.code); setOut(null); }} />
          <span>{c.label}{!c.anonymous && <span className="muted"> · goes privately to the {c.goes_to}</span>}</span>
        </label>
      ))}
      {cat?.anonymous ? (
        <div className="notice small"><MessageCircle size={13} /> Your words are grouped into themes by AI after names are removed. HR sees themes, not you.
          Your name, account and the time are not stored, only the day and a broad group (your company and, for a large department, the department).
          HR sees a theme only when at least {data.k_min} people raise it.</div>
      ) : (
        <div className="notice small"><Lock size={13} /> This is not anonymous: it goes, exactly as you write it, to the {cat?.goes_to} so they can contact you.
          No AI reads it and nothing is summarised or scored.</div>
      )}
      <textarea style={{ ...input, minHeight: 120 }} maxLength={data.max_text_chars} value={text} onChange={(e) => setText(e.target.value)}
        placeholder={cat?.anonymous ? "What is getting in the way, and what would help?" : "Tell them what happened."} />
      {cat?.anonymous && (
        <label className="row small" style={{ gap: 6, flexWrap: "nowrap", alignItems: "flex-start" }}><input type="checkbox" checked={wantsReply} onChange={(e) => setWantsReply(e.target.checked)} />
          I'd like HR to reply (you read the reply with your receipt code; HR still won't know it's you)</label>
      )}
      <div><button className="btn primary" disabled={busy || !text.trim()} onClick={send}><Send size={14} /> Send</button></div>
      {err && <div className="refusal small">{err}</div>}
      {out && out.anonymous && (
        <div className="notice">
          <b>Received.</b> Your receipt code is <b style={{ fontSize: 18, letterSpacing: 1 }}>{out.receipt}</b>. Write it down: it is the only way to see
          HR's reply, and we cannot look it up for you.
          <div className="small muted" style={{ marginTop: 6 }}>Stored as: "{out.stored_text}" · {out.group.department ? `${out.group.department}, ` : ""}{out.group.entity || ""}</div>
        </div>
      )}
      {out && !out.anonymous && <div className="notice">{out.message}</div>}
    </section>
  );
}

function CheckReceipt() {
  const [code, setCode] = useState("");
  const [st, setSt] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);
  async function check() {
    setErr(null); setSt(null);
    try { setSt(await api.post("/api/grievance/status", { receipt: code })); } catch (e: any) { setErr(e.message); }
  }
  const STATE: Record<string, string> = { received: "Received, waiting to be grouped into a theme", grouped: "Grouped into a theme", replied: "HR has replied" };
  return (
    <section className="panel panel-pad stack" style={{ gap: 8 }}>
      <h2 style={{ margin: 0 }}>Check with your receipt code</h2>
      <div className="row" style={{ gap: 6 }}>
        <input style={input} value={code} placeholder="e.g. ABCD-EFGH-JKLM" onChange={(e) => setCode(e.target.value)} />
        <button className="btn" disabled={!code.trim()} onClick={check}><Search size={14} /> Check</button>
      </div>
      {err && <div className="refusal small">{err}</div>}
      {st && (
        <div className="stack small" style={{ gap: 6 }}>
          <div><span className="tag">{STATE[st.state]}</span> <span className="muted">sent {st.day}</span></div>
          <div className="muted">"{st.text}"</div>
          {st.theme && <div>Theme: <b>{st.theme}</b> · {st.theme_visible_to_hr ? "HR can see this theme." : `HR will see this theme once ${st.k_min} people raise it.`}</div>}
          {st.reply && <div className="notice"><b>HR replied</b> ({st.reply_day}): {st.reply}</div>}
          {st.wants_reply && !st.reply && <div className="muted">No reply yet.</div>}
          {st.actions.map((a: any) => <div key={a.id} className="notice">You said, we did: {a.note}</div>)}
        </div>
      )}
    </section>
  );
}

export function Board({ actions }: { actions: any[] }) {
  return (
    <section className="panel panel-pad stack" style={{ gap: 8 }}>
      <h2 style={{ margin: 0 }}>You said, we did</h2>
      {actions.map((a) => (
        <div key={a.id} className="stack small" style={{ gap: 2 }}>
          <b>{a.label}</b><span>{a.note}</span><span className="muted">{a.posted_by}, {a.day}</span>
        </div>
      ))}
      {!actions.length && <div className="small muted">Nothing posted yet. When HR acts on a theme, it appears here for everyone.</div>}
    </section>
  );
}
