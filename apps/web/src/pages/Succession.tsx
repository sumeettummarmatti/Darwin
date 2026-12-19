import { t as say } from "../languages";
import { useState } from "react";
import { api } from "../api";
import { usePoll } from "../hooks";

// Succession: for each leader below you, who could take over and how soon. People name people; no AI is used.
const STATE: Record<string, [string, string]> = { none: ["Nobody named", "seal"], growing: ["Somebody is growing into it", "rule"], covered: ["Somebody is ready", "ok"] };

export default function Succession() {
  const [data, reload, error] = usePoll<any>("/api/succession", 10000);
  const [open, setOpen] = useState<string | null>(null);
  if (error) return <div className="refusal">{error}</div>;
  if (!data) return <div className="empty">Loading the plans…</div>;
  const role = data.roles.find((r: any) => r.holder_id === open) || data.roles[0];
  const count = (s: string) => data.roles.filter((r: any) => r.state === s).length;
  return (
    <>
      <div className="page-head"><h1>{say("Succession")}</h1><p>Who could take over from each team leader. People name people here, with a reason; AI is not used. Nobody is told by this tool that they were named, and nobody sees the plan for their own role.</p></div>
      {!role ? <div className="empty">No team leaders report to you, so there is nothing to plan.</div> : <>
        <p className="small muted">{count("covered")} covered, {count("growing")} growing, {count("none")} with nobody named.</p>
        <div className="split ticket-split"><div className="panel ticket-list">{data.roles.map((r: any) => <button key={r.holder_id} className={r === role ? "active" : ""} onClick={() => setOpen(r.holder_id)}><b>{r.holder}</b><span className="small muted">{r.role}, leads {r.team}</span><span><span className={`tag ${STATE[r.state][1]}`}>{STATE[r.state][0]}</span></span></button>)}</div>
          <Plan key={role.holder_id} role={role} data={data} reload={reload} /></div></>}
    </>
  );
}

function Plan({ role, data, reload }: { role: any; data: any; reload: () => void }) {
  const empty = { person_id: "", ready: "year", reason: "" };
  const [form, setForm] = useState(empty);
  const [error, setError] = useState("");
  const send = async (body: any) => { try { await api.post(`/api/succession/${role.holder_id}`, body); setForm(empty); setError(""); reload(); } catch (e: any) { setError(e.message); } };
  return (
    <section className="panel panel-pad stack"><div><h2 style={{ margin: 0 }}>If {role.holder} moved on</h2><div className="small muted">{role.role}</div></div>
      {Object.entries(data.ready).map(([id, label]) => { const named = role.named.filter((n: any) => n.ready === id); return <div key={id}><h3 style={{ margin: "0 0 4px", fontSize: 15 }}>{label as string}</h3>
        {named.length ? named.map((n: any) => <div key={n.person_id} className="row heir"><div><b>{n.name}</b> <span className="small muted">{n.role}</span><div>{n.reason}</div><div className="small muted">Named by {n.named_by}</div></div><span className="spacer" /><button className="btn small ghost" onClick={() => send({ person_id: n.person_id, remove: true })}>Remove</button></div>) : <p className="small muted" style={{ margin: 0 }}>Nobody yet</p>}</div>; })}
      <div className="stack time-fix heir-form"><label>Name someone<select value={form.person_id} onChange={(e) => setForm({ ...form, person_id: e.target.value })}><option value="">Choose a person</option>{data.people.filter((p: any) => p.id !== role.holder_id).map((p: any) => <option key={p.id} value={p.id}>{p.name}</option>)}</select></label>
        <label>How ready<select value={form.ready} onChange={(e) => setForm({ ...form, ready: e.target.value })}>{Object.entries(data.ready).map(([id, l]) => <option key={id} value={id}>{l as string}</option>)}</select></label>
        <label>What have you seen them do?<input maxLength={300} value={form.reason} onChange={(e) => setForm({ ...form, reason: e.target.value })} /></label>{error && <div className="refusal small">{error}</div>}
        <div><button className="btn primary" disabled={!form.person_id || !form.reason.trim()} onClick={() => send(form)}>Add to the plan</button></div></div></section>
  );
}
