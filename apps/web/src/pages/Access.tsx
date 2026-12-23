import { useState } from "react";
import { Check, Minus } from "lucide-react";
import { humanize } from "../components/Pretty";
import { api } from "../api";
import { usePoll } from "../hooks";
import { t as say } from "../languages";
import { MODULES } from "../modules";

// Who can see what. The server says what the rules file opens; the other pages carry their roles in modules.ts.
const LABEL: Record<string, string> = { story: "Start here", inbox: "Approvals", runs: "Activity", talent: "Fair sourcing", governance: "Controls", policies: "Rules", audit: "History" };
const roleWords = (role: string) => role.split("_").map((w) => (["hr", "it", "dpo"].includes(w) ? w.toUpperCase() : w)).join(" ");
type Row = { id: string; label: string; open: boolean; why: string };

export default function Access() {
  const [data, reload, failed] = usePoll<any>("/api/access", 30000);
  const [who, setWho] = useState("");
  if (failed) return <div className="refusal">{failed}</div>;
  if (!data) return <div className="empty">Loading access…</div>;
  const person = data.people.find((p: any) => p.id === who) || data.people[0];
  const core: Row[] = Object.entries(person.pages).map(([id, a]: [string, any]) => ({ id, label: LABEL[id] || humanize(id), open: a.allowed, why: a.allowed ? `Rule ${a.rule}` : a.message }));
  const modules: Row[] = MODULES.filter((m) => !(m.id in person.pages)).map((m) => {
    const role = m.roles?.find((r) => person.roles.includes(r));
    const all = person.full_access && !m.onlyRoles;
    const open = !m.roles || all || !!role;
    return { id: m.id, label: m.label, open, why: !m.roles ? "Open to everyone" : all ? "HR sees every page" : role ? `As ${roleWords(role)}` : `Only for ${m.roles.map((r) => roleWords(r)).join(", ")}` };
  });
  const rows = [...core, ...modules].sort((a, b) => a.label.localeCompare(b.label));
  return <>
    <div className="page-head"><h1>{say("Who can see what")}</h1><p>Choose a person to see which pages they can open, and why. Opening a page never shows more than its own rules allow.</p></div>
    <section className="panel panel-pad row time-fix" style={{ marginBottom: 16 }}><label style={{ flex: 1, maxWidth: 420 }}>Person<select value={person.id} onChange={(e) => setWho(e.target.value)}>{data.people.map((p: any) => <option key={p.id} value={p.id}>{p.name}, {p.title}</option>)}</select></label>
      <div><div className="small muted">Roles</div><div className="row" style={{ flexWrap: "wrap" }}>{person.role_labels.map((r: string) => <span key={r} className="tag">{r.charAt(0).toUpperCase() + r.slice(1)}</span>)}</div></div></section>
    {data.can_grant && <Roles key={person.id} person={person} grantable={data.grantable} reload={reload} />}
    <div className="access-two">{[true, false].map((open) => { const part = rows.filter((r) => r.open === open); return <section key={String(open)} className="panel panel-pad"><h2 style={{ margin: "0 0 8px" }}>{open ? "Can open" : "Cannot open"} ({part.length})</h2>
      {part.map((r) => <div key={r.id} className="access-row">{open ? <Check size={17} color="var(--ok)" aria-hidden /> : <Minus size={17} aria-hidden />}<span><b>{r.label}</b><span className="small muted">{r.why}</span></span></div>)}{!part.length && <p className="muted">Nothing.</p>}</section>; })}</div>
    <p className="small muted">From {data.policy}. What each role opens is set in that rules file, which is checked before it is used.</p></>;
}

// The HR head gives someone one more role, or takes it back. A role that came with the job stays.
function Roles({ person, grantable, reload }: { person: any; grantable: any[]; reload: () => void }) {
  const [role, setRole] = useState("");
  const [why, setWhy] = useState("");
  const [error, setError] = useState("");
  const [done, setDone] = useState("");
  const change = async (id: string, give: boolean) => {
    try {
      await api.post("/api/access/roles", { person: person.id, role: id, give, reason: why });
      setError(""); setWhy(""); setRole(""); setDone(give ? `${person.name} has the role now.` : `${person.name} no longer has the role.`); reload();
    } catch (e: any) { setDone(""); setError(e.message); }
  };
  const free = grantable.filter((g) => !person.roles.includes(g.id));
  return <section className="panel panel-pad stack" style={{ marginBottom: 16 }}>
    <h2 style={{ margin: 0 }}>Give or take back a role</h2>
    <p className="small muted" style={{ margin: 0 }}>Only you can do this, and it is written to the history log. HR, finance, legal, privacy and ethics roles can't be given here.</p>
    <div className="row time-fix" style={{ flexWrap: "wrap" }}>
      <label>Role<select value={role} onChange={(e) => setRole(e.target.value)}><option value="">Choose a role</option>{free.map((g) => <option key={g.id} value={g.id}>{g.label}: {g.lets}</option>)}</select></label>
      <label style={{ flex: 1 }}>Why<input value={why} maxLength={200} onChange={(e) => setWhy(e.target.value)} /></label>
      <button className="btn primary" disabled={!role} onClick={() => change(role, true)}>Give this role</button></div>
    {person.granted.map((id: string) => <div key={id} className="row"><span className="tag ok">{grantable.find((g) => g.id === id)?.label || id}</span><span className="small muted">Given here</span><button className="btn small" onClick={() => change(id, false)}>Take it back</button></div>)}
    {done && <div className="notice small">{done}</div>}{error && <div className="refusal small">{error}</div>}
  </section>;
}
