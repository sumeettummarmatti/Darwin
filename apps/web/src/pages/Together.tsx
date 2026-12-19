import { useState } from "react";
import { CalendarDays, HandHeart, Heart, Megaphone } from "lucide-react";
import { api } from "../api";
import { useApp } from "../context";
import { usePoll } from "../hooks";

// Together: the company feed, with thanks to colleagues beside it. The server sets the limits and hides small poll results.
const newKey = () => `tg-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
const nice = (d: string) => new Date(d.length > 10 ? d : `${d}T00:00:00`).toLocaleDateString("en-IN", { day: "numeric", month: "long" });
const HINT: Record<string, string> = { post: "Share something with your colleagues", poll: "Ask a question", event: "What is happening, and where?", news: "What should everyone know?" };

export default function Together() {
  const { toast } = useApp();
  const [data, reload, error] = usePoll<any>("/api/together", 6000);
  if (error) return <div className="refusal">{error}</div>;
  if (!data) return <div className="empty">Loading the feed…</div>;
  const send = async (path: string, body: any) => { try { await api.post(path, body); reload(); return ""; } catch (e: any) { return e.message as string; } };
  const quick = async (id: string, body: any) => { const problem = await send(`/api/together/${id}`, body); if (problem) toast(problem); };
  return (
    <>
      <div className="page-head"><h1>Together</h1><p>News, questions and thanks from around the company.</p></div>
      {data.news.map((n: any) => <section key={n.id} className="feed-news"><Megaphone size={20} aria-hidden /><div><b>{n.text}</b><div className="small">{n.name}, {nice(n.at)}</div></div>{n.can_remove && <button className="btn small ghost" onClick={() => quick(n.id, { what: "remove" })}>Take down</button>}</section>)}
      <div className="feed">
        <div><Write data={data} send={send} />{data.posts.length ? data.posts.map((p: any) => <Post key={p.id} p={p} quick={quick} send={send} />) : <div className="empty">Nothing here yet. Say hello.</div>}</div>
        <aside><Thank data={data} send={send} />
          {data.received.length > 0 && <section className="panel panel-pad"><h2>Thanks you received</h2>{data.received.slice(0, 4).map((r: any, i: number) => <p key={i} className="feed-got"><b>{r.for}</b>{r.text}<span className="small muted">{r.name}, {nice(r.at)}</span></p>)}</section>}
          {data.moments.length > 0 && <section className="panel panel-pad"><h2>This week</h2>{data.moments.map((m: any) => <p key={m.name} className="small" style={{ margin: "8px 0 0" }}><b>{m.name}</b>, {m.years} {m.years === 1 ? "year" : "years"} here on {nice(m.day)}</p>)}</section>}</aside>
      </div>
    </>
  );
}

function Write({ data, send }: { data: any; send: (p: string, b: any) => Promise<string> }) {
  const empty = { kind: "post", text: "", date: "", choices: ["", ""], only_department: false };
  const [form, setForm] = useState<any>(empty);
  const [key, setKey] = useState(newKey);
  const [error, setError] = useState("");
  const { go } = useApp();
  const submit = async () => { const problem = await send("/api/together", { ...form, idempotency_key: key }); setError(problem); if (!problem) { setForm(empty); setKey(newKey()); } };
  return (
    <section className="panel panel-pad stack time-fix feed-write">
      <div className="row" role="group" aria-label="What to post">{Object.entries(data.kinds).map(([id, label]) => <button key={id} className={`btn small ${form.kind === id ? "primary" : "ghost"}`} aria-pressed={form.kind === id} onClick={() => setForm({ ...form, kind: id })}>{label as string}</button>)}</div>
      <textarea rows={2} maxLength={600} aria-label={HINT[form.kind]} placeholder={HINT[form.kind]} value={form.text} onChange={(e) => setForm({ ...form, text: e.target.value })} />
      {form.kind === "poll" && form.choices.map((c: string, i: number) => <input key={i} aria-label={`Choice ${i + 1}`} placeholder={`Choice ${i + 1}`} value={c} onChange={(e) => setForm({ ...form, choices: form.choices.map((x: string, j: number) => (j === i ? e.target.value : x)) })} />)}
      {form.kind === "poll" && form.choices.length < 5 && <div><button className="btn small ghost" onClick={() => setForm({ ...form, choices: [...form.choices, ""] })}>Add a choice</button></div>}
      {form.kind === "event" && <label>Date<input type="date" value={form.date} onChange={(e) => setForm({ ...form, date: e.target.value })} /></label>}
      {error && <div className="refusal small">{error} {error.includes("Speak up") && <button className="btn small" onClick={() => go("grievance")}>Open Speak up</button>}</div>}
      <div className="row">{form.kind !== "news" && data.department && <label className="pay-choice small"><input type="checkbox" checked={form.only_department} onChange={(e) => setForm({ ...form, only_department: e.target.checked })} />Only {data.department}</label>}<span className="spacer" /><button className="btn primary" disabled={!form.text.trim()} onClick={submit}>Post</button></div>
    </section>
  );
}

function Post({ p, quick, send }: { p: any; quick: (id: string, b: any) => void; send: (p: string, b: any) => Promise<string> }) {
  const [text, setText] = useState<string | null>(null);
  const [key, setKey] = useState(newKey);
  const [error, setError] = useState("");
  const comment = async () => { const problem = await send(`/api/together/${p.id}`, { what: "comment", text, idempotency_key: key }); setError(problem); if (!problem) { setText(null); setKey(newKey()); } };
  return (
    <article className={`panel panel-pad feed-post ${p.kind}`}>
      {p.kind === "thanks" && <div className="feed-thanks"><HandHeart size={18} aria-hidden /><span><b>{p.name}</b> thanked <b>{p.to}</b>. {p.for}</span></div>}
      {p.kind !== "thanks" && <div className="small muted"><b>{p.name}</b>, {nice(p.at)}{p.only_department && ", only your department"}</div>}
      <p className="feed-text">{p.text}</p>
      {p.kind === "event" && <div className="row"><span className="row"><CalendarDays size={16} aria-hidden /> {nice(p.date)}</span><span className="small muted">{p.going} going</span><button className={`btn small ${p.i_go ? "primary" : ""}`} aria-pressed={p.i_go} onClick={() => quick(p.id, { what: "going" })}>{p.i_go ? "You are going" : "I will be there"}</button></div>}
      {p.kind === "poll" && <div className="stack" style={{ gap: 6 }}>{p.choices.map((c: any) => (
        <button key={c.label} className={`feed-choice ${p.my_vote === c.label ? "mine" : ""}`} disabled={!!p.my_vote} onClick={() => quick(p.id, { what: "vote", choice: c.label })}><i style={{ width: p.my_vote && c.votes != null ? `${(100 * c.votes) / Math.max(p.votes, 1)}%` : 0 }} /><span>{c.label}</span>{p.my_vote && c.votes != null && <b>{c.votes}</b>}</button>))}
        <span className="small muted">{p.votes} {p.votes === 1 ? "vote" : "votes"}. {p.result_hidden ? "The result shows after three votes. " : ""}Nobody sees who chose what.</span></div>}
      {p.comments.map((c: any, i: number) => <p key={i} className="feed-comment"><b>{c.name}</b> {c.text}</p>)}
      <div className="row feed-actions"><button className="btn small ghost" aria-pressed={p.liked} aria-label={`Like, ${p.likes} so far`} onClick={() => quick(p.id, { what: "like" })}><Heart size={15} fill={p.liked ? "var(--seal)" : "none"} color={p.liked ? "var(--seal)" : "currentColor"} /> {p.likes || "Like"}</button>
        {text === null && <button className="btn small ghost" onClick={() => setText("")}>Comment</button>}<span className="spacer" />{p.can_remove && <button className="btn small ghost" onClick={() => quick(p.id, { what: "remove" })}>Take down</button>}</div>
      {text !== null && <div className="row time-fix"><input autoFocus aria-label="Your comment" value={text} onChange={(e) => setText(e.target.value)} onKeyDown={(e) => e.key === "Enter" && text.trim() && comment()} style={{ flex: 1 }} /><button className="btn small" disabled={!text.trim()} onClick={comment}>Add</button></div>}
      {error && <div className="refusal small">{error}</div>}
    </article>
  );
}

function Thank({ data, send }: { data: any; send: (p: string, b: any) => Promise<string> }) {
  const { toast } = useApp();
  const [form, setForm] = useState({ to: "", value: "helped", text: "" });
  const [key, setKey] = useState(newKey);
  const [error, setError] = useState("");
  const submit = async () => { const problem = await send("/api/together", { ...form, kind: "thanks", idempotency_key: key }); setError(problem); if (!problem) { setForm({ ...form, to: "", text: "" }); setKey(newKey()); toast("Your thanks are on the feed."); } };
  return (
    <section className="panel panel-pad stack time-fix"><div><h2>Thank someone</h2><p className="small muted" style={{ margin: "4px 0 0" }}>{data.thanks_left} left this month. Thanks never count towards ratings or pay.</p></div>
      <label>Who<select value={form.to} onChange={(e) => setForm({ ...form, to: e.target.value })}><option value="">Choose a colleague</option>{data.people.map((p: any) => <option key={p.id} value={p.id}>{p.name}</option>)}</select></label>
      <label>What for<select value={form.value} onChange={(e) => setForm({ ...form, value: e.target.value })}>{Object.entries(data.values).map(([id, l]) => <option key={id} value={id}>{l as string}</option>)}</select></label>
      <label>In your words<textarea rows={2} maxLength={600} value={form.text} onChange={(e) => setForm({ ...form, text: e.target.value })} /></label>
      {error && <div className="refusal small">{error}</div>}<div><button className="btn primary" disabled={!form.to || !form.text.trim() || !data.thanks_left} onClick={submit}>Say thank you</button></div></section>
  );
}
