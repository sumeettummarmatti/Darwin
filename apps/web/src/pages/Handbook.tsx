import { t as say } from "../languages";
import { useEffect, useRef, useState } from "react";
import { Check } from "lucide-react";
import { api } from "../api";
import { usePoll } from "../hooks";

// Company policies: read one to the end, then sign that exact text. HR publishes, changes, and sees who has not signed.
const nice = (d: string) => new Date(d).toLocaleDateString("en-IN", { day: "numeric", month: "long", year: "numeric" });

export default function Handbook() {
  const [data, reload, failed] = usePoll<any>("/api/handbook", 10000);
  const [open, setOpen] = useState("");
  const [edit, setEdit] = useState<any>(null);
  if (failed) return <div className="refusal">{failed}</div>;
  if (!data) return <div className="empty">Loading policies…</div>;
  const policy = data.policies.find((p: any) => p.id === open) || data.policies[0];
  const waiting = data.policies.filter((p: any) => p.must_sign).length;
  return <>
    <div className="page-head"><h1>{say("Company policies")}</h1><p>{waiting ? `${waiting} for you to read and sign, within ${data.days_to_sign} days.` : "You have signed everything that is for you."}</p></div>
    {data.can_publish && !edit && <div style={{ marginBottom: 16 }}><button className="btn" onClick={() => setEdit({ title: "", audience: "everyone", text: "" })}>Publish a policy</button></div>}
    {edit ? <Edit start={edit} data={data} done={(saved) => { setEdit(null); if (saved) reload(); }} /> : policy ? <div className="split handbook">
      <section className="panel"><nav aria-label="Policies">{data.policies.map((p: any) => <button key={p.id} className={policy.id === p.id ? "active" : ""} aria-current={policy.id === p.id} onClick={() => setOpen(p.id)}><span>{p.title}</span>{p.must_sign ? <span className="tag warn">To sign</span> : p.signed_at ? <span className="tag ok">Signed</span> : null}</button>)}</nav></section>
      <Read key={policy.id + policy.version} p={policy} reload={reload} onEdit={data.can_publish ? () => setEdit(policy) : undefined} /></div> : <div className="empty">No policies yet.</div>}
  </>;
}

function Read({ p, reload, onEdit }: { p: any; reload: () => void; onEdit?: () => void }) {
  const box = useRef<HTMLDivElement>(null);
  const [end, setEnd] = useState(false);
  const [error, setError] = useState("");
  const look = () => { const b = box.current; if (b && b.scrollTop + b.clientHeight >= b.scrollHeight - 8) setEnd(true); };
  useEffect(look, [p.id]);
  const sign = async () => { try { await api.post(`/api/handbook/${p.id}/sign`, { read_to_end: end, fingerprint: p.fingerprint }); setError(""); reload(); } catch (e: any) { setError(e.message); } };
  return <section className="panel panel-pad stack"><div className="row"><div><h2 style={{ margin: 0 }}>{p.title}</h2><div className="small muted">Version {p.version}, published by {p.by_name} on {nice(p.at)}</div></div><span className="spacer" />{onEdit && <button className="btn small" onClick={onEdit}>Change it</button>}</div>
    <div ref={box} className="handbook-text" tabIndex={0} onScroll={look}>{p.text}</div>
    {p.signed_at && <div className="row small"><Check size={16} color="var(--ok)" /> You signed this version on {nice(p.signed_at)}.</div>}
    {p.must_sign && <div className="row"><button className="btn primary" disabled={!end} onClick={sign}>I have read this and I agree</button>{!end && <span className="small muted">Read to the end first.</span>}</div>}{error && <div className="refusal small">{error}</div>}
    {p.asked !== undefined && <details><summary>{p.asked - p.missing.length} of {p.asked} have signed{p.late ? ", and it is overdue" : ""}</summary><p className="small muted">{p.missing.length ? `Not yet: ${p.missing.slice(0, 40).join(", ")}${p.missing.length > 40 ? ` and ${p.missing.length - 40} more` : ""}.` : "Everybody has signed."}</p></details>}</section>;
}

function Edit({ start, data, done }: { start: any; data: any; done: (saved: boolean) => void }) {
  const [form, setForm] = useState({ id: start.id, title: start.title, audience: start.audience, text: start.text });
  const [error, setError] = useState("");
  const save = async () => { try { await api.post("/api/handbook", form); done(true); } catch (e: any) { setError(e.message); } };
  return <section className="panel panel-pad stack time-fix"><h2 style={{ margin: 0 }}>{form.id ? "Publish a new version" : "Publish a policy"}</h2>{form.id && <p className="small muted" style={{ margin: 0 }}>Everybody it is for will be asked to sign again.</p>}
    <div className="hours-dates"><label>Title<input maxLength={120} value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} /></label><label>Who signs it<select value={form.audience} onChange={(e) => setForm({ ...form, audience: e.target.value })}>{Object.entries(data.audiences).map(([id, l]) => <option key={id} value={id}>{l as string}</option>)}</select></label></div>
    <label>The policy<textarea rows={14} value={form.text} onChange={(e) => setForm({ ...form, text: e.target.value })} /></label>{error && <div className="refusal small">{error}</div>}<div className="row"><button className="btn primary" onClick={save}>Publish</button><button className="btn ghost" onClick={() => done(false)}>Cancel</button></div></section>;
}
