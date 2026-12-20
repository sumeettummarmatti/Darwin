import { Paperclip } from "lucide-react";
import { readFile, smallPhoto } from "../files";
import { t as say } from "../languages";
import { useState } from "react";
import { api } from "../api";
import { useApp } from "../context";
import { usePoll } from "../hooks";

// Helpdesk: your tickets and, for the teams that answer, the desk. A private matter is sent to Speak up by the server.
const newKey = () => `tk-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
const when = (t: string) => new Date(t).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });

export default function Tickets() {
  const [data, reload, error] = usePoll<any>("/api/tickets", 5000);
  const [tab, setTab] = useState("mine");
  const [at, setAt] = useState<string | null>(null);
  const [topic, setTopic] = useState("it");
  if (error) return <div className="refusal">{error}</div>;
  if (!data) return <div className="empty">Loading tickets…</div>;
  const tabs = [["mine", "My tickets"], ["new", "Ask for help"], ...(data.desk ? [["desk", `To answer (${data.numbers.open})`]] : [])];
  const list = tab === "desk" ? data.desk : data.mine, open = list?.find((t: any) => t.id === at) || list?.[0], n = data.numbers;
  return (
    <>
      <div className="page-head"><h1>{say("Helpdesk")}</h1><p>Ask once, and it goes to the team that can fix it. For harassment, bullying or wrongdoing use Speak up, which is private.</p></div>
      <div className="tabs" role="tablist">{tabs.map(([id, label]) => <button key={id} role="tab" aria-selected={tab === id} className={tab === id ? "active" : ""} onClick={() => { setTab(id); setAt(null); }}>{label}</button>)}</div>
      {tab === "desk" && <p className="small muted">{n.late ? `${n.late} past the target. ` : "Nothing is past its target. "}{n.in_time != null && `${n.in_time}% answered in time. `}{n.score != null && `People gave ${n.score} out of 5.`}</p>}
      {tab === "new" ? <Ask key={topic} first={topic} data={data} onSent={() => { setTab("mine"); reload(); }} /> : !list?.length ? tab === "desk" ? <div className="empty">Nothing to answer.</div> : <Topics data={data} pick={(id) => { setTopic(id); setTab("new"); }} /> : (
        <div className="split ticket-split"><div className="panel ticket-list">{list.map((t: any) => <button key={t.id} className={open?.id === t.id ? "active" : ""} onClick={() => setAt(t.id)}><b>{t.title}</b><span className="small muted">{t.id}{tab === "desk" && `, ${t.name}`}, {t.topic_label}</span>
          <span>{t.state === "closed" ? <span className="tag ok">Closed</span> : <span className="tag rule">Open</span>} {t.urgent && <span className="tag seal">Urgent</span>} {t.late && t.state !== "closed" && <span className="tag seal">Past its target</span>}</span></button>)}</div>
          {open && <Thread key={open.id + open.state} t={open} desk={tab === "desk"} reload={reload} />}</div>)}
    </>
  );
}

function Thread({ t, desk, reload }: { t: any; desk: boolean; reload: () => void }) {
  const [text, setText] = useState("");
  const [file, setFile] = useState<any>(null);
  const [error, setError] = useState("");
  const act = async (move: string, more = {}) => { try { await api.post(`/api/tickets/${t.id}`, { move, text, file, ...more }); setText(""); setFile(null); setError(""); reload(); } catch (e: any) { setError(e.message); } };
  return (
    <section className="panel panel-pad stack"><div><h2 style={{ margin: 0 }}>{t.title}</h2><p className="small muted" style={{ margin: "2px 0 0" }}>Target: an answer within {t.target_hours} hours. {t.taken_by ? `${t.taken_by} is on it.` : "Nobody has picked it up yet."}</p></div>
      {t.messages.map((m: any, i: number) => <div key={i} className={`ticket-said ${m.staff ? "staff" : ""}`}><div className="small muted">{m.author}, {when(m.at)}</div>{m.text}{m.file_id && <div><a className="btn small" href={`/api/tickets/${t.id}/files/${m.file_id}`} download={m.file_name}><Paperclip size={14} aria-hidden /> {m.file_name}</a></div>}</div>)}
      {t.state !== "closed" ? <div className="stack time-fix"><textarea rows={3} aria-label="Your reply" placeholder="Write a reply" value={text} onChange={(e) => setText(e.target.value)} /><Attach file={file} setFile={setFile} setError={setError} />
        <div className="row"><button className="btn" disabled={!text.trim()} onClick={() => act("reply")}>Reply</button>{desk && <><button className="btn primary" disabled={!text.trim()} onClick={() => act("close")}>Reply and close</button>{!t.taken_by && <button className="btn ghost" onClick={() => act("take")}>I will take this</button>}</>}</div></div>
        : !desk && <div className="row small"><span>{t.score ? `You gave this ${t.score} out of 5.` : "Did that help?"}</span>{!t.score && [1, 2, 3, 4, 5].map((s) => <button key={s} className="btn small" aria-label={`${s} out of 5`} onClick={() => act("score", { score: s })}>{s}</button>)}<span className="spacer" /><button className="btn small ghost" onClick={() => act("reopen")}>Open it again</button></div>}
      {error && <div className="refusal small">{error}</div>}</section>
  );
}

// One file with a message: a picture of the problem, or a PDF.
function Attach({ file, setFile, setError }: { file: any; setFile: (f: any) => void; setError: (e: string) => void }) {
  const pick = async (chosen?: File) => { if (!chosen) return; try { setFile(chosen.type.startsWith("image/") ? { ...(await smallPhoto(chosen)), name: chosen.name.replace(/\.[^.]+$/, ".jpg") } : await readFile(chosen)); setError(""); } catch { setError("That file could not be read. Choose a picture or a PDF."); } };
  return file ? <div className="row small"><Paperclip size={14} aria-hidden /> {file.name}<button type="button" className="btn small ghost" onClick={() => setFile(null)}>Remove</button></div>
    : <div><label className="btn small ghost feed-pick" style={{ width: "fit-content" }}><Paperclip size={15} aria-hidden /> Attach a picture or PDF<input type="file" aria-label="Attach a picture or PDF" accept="image/png,image/jpeg,application/pdf" onChange={(e) => { pick(e.target.files?.[0]); e.target.value = ""; }} /></label></div>;
}

function Topics({ data, pick }: { data: any; pick: (topic: string) => void }) {
  return <section><h2 style={{ margin: "0 0 12px" }}>What do you need help with?</h2><div className="journey-cards">{Object.entries(data.topics).map(([id, label]) =>
    <button key={id} className="journey-card" onClick={() => pick(id)}><b>{label as string}</b><span>Usually answered within {data.targets[id]} hours</span></button>)}</div></section>;
}

function Ask({ data, first, onSent }: { data: any; first: string; onSent: () => void }) {
  const { go, toast } = useApp();
  const [form, setForm] = useState<any>({ topic: first, title: "", text: "", urgent: false });
  const [file, setFile] = useState<any>(null);
  const [error, setError] = useState("");
  const [key] = useState(newKey);
  const send = async () => { try { await api.post("/api/tickets", { ...form, file, idempotency_key: key }); toast("Sent."); onSent(); } catch (e: any) { setError(e.message); } };
  return (
    <section className="panel panel-pad stack time-fix" style={{ maxWidth: 640 }}>
      <label>What is it about?<select value={form.topic} onChange={(e) => setForm({ ...form, topic: e.target.value })}>{Object.entries(data.topics).map(([id, l]) => <option key={id} value={id}>{l as string}</option>)}</select></label>
      <label>Title<input value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} /></label>
      <label>What do you need?<textarea rows={5} value={form.text} onChange={(e) => setForm({ ...form, text: e.target.value })} /></label>
      <label className="pay-choice"><input type="checkbox" checked={form.urgent} onChange={(e) => setForm({ ...form, urgent: e.target.checked })} />I cannot work until this is fixed</label>
      <Attach file={file} setFile={setFile} setError={setError} />
      {error && <div className="refusal small">{error} {error.includes("Speak up") && <button className="btn small" onClick={() => go("grievance")}>Open Speak up</button>}</div>}
      <div className="row"><button className="btn primary" disabled={!form.title.trim() || !form.text.trim()} onClick={send}>Send</button><span className="small muted">Usually answered within {form.urgent ? data.urgent_hours : data.targets[form.topic]} hours.</span></div></section>
  );
}
