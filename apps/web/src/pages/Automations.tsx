import { Tabs } from "../components/Pretty";
import { t as say } from "../languages";
import { useState } from "react";
import { ArrowDown, Plug, Plus, X } from "lucide-react";
import { api } from "../api";
import { humanize } from "../components/Pretty";
import { useApp } from "../context";
import { usePoll } from "../hooks";

// Automations: when this happens, do that. Made by clicking, checked like any other process. The second tab lists the systems we can reach.
type Step = { kind: string; words: string; team: string };
const when = (d: string) => new Date(d).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });
const RUN: Record<string, string> = { completed: "Done", running: "Running", waiting: "Waiting for a person" };

export default function Automations() {
  const { go, toast } = useApp();
  const [data, reload, failed] = usePoll<any>("/api/automations", 5000);
  const [tab, setTab] = useState("automations");
  const [form, setForm] = useState<any>(null);
  if (failed) return <div className="refusal">{failed}</div>;
  if (!data) return <div className="empty">Loading automations…</div>;
  const flip = async (a: any) => { try { await api.post(`/api/automations/${a.id}/switch`, { on: !a.on }); reload(); } catch (e: any) { toast(e.message); } };
  return <>
    <div className="page-head"><h1>{say("Automations")}</h1><p>When something happens, do the next thing without being asked. An automation never approves, rejects or rates anyone.</p></div>
    <Tabs tabs={[["automations", "Automations"], ["ready", "Ready-made"], ["systems", "Connected systems"], ["keys", "Keys for other systems"]]} at={tab} pick={setTab} />
    {tab === "systems" ? <Systems systems={data.systems} /> : tab === "keys" ? <Keys /> : tab === "ready" ? <Ready data={data} use={(x) => { setForm(x); setTab("automations"); }} /> : form ? <Builder data={data} start={form} done={(made) => { setForm(null); if (made) { toast("It is on. It starts with the next event."); reload(); } }} /> : <div className="stack" style={{ gap: 16 }}>
      <div><button className="btn primary" onClick={() => setForm({ name: "", event: "", steps: [{ kind: "ticket", words: "", team: "hr_ops" }] })}><Plus size={15} aria-hidden /> New automation</button></div>
      {data.automations.map((a: any) => <section key={a.id} className="panel panel-pad stack"><div className="row"><div><h2 style={{ margin: 0 }}>{a.name}</h2><span className="small muted">Made by {a.by_name}</span></div><span className="spacer" /><span className={`tag ${a.on ? "ok" : ""}`}>{a.on ? "On" : "Off"}</span><button className="btn small" onClick={() => flip(a)}>{a.on ? "Turn off" : "Turn on"}</button></div>
        <p style={{ margin: 0 }}><b>When:</b> {a.event}{a.only_for && <>, <b>only for</b> {a.only_for}</>}</p><ol className="auto-steps">{a.steps.map((s: any, n: number) => <li key={n}><b>{s.label}{s.kind === "task" && ` (${s.team})`}:</b> {s.words}</li>)}</ol>
        {a.last.length ? <div className="row small"><span className="muted">{a.runs} {a.runs === 1 ? "run" : "runs"}. Latest:</span>{a.last.map((r: any) => <button key={r.id} className="btn small ghost" onClick={() => go(`runs/${r.id}`)}>{r.who}, {when(r.at)}: {RUN[r.state] || humanize(r.state)}</button>)}</div> : <span className="small muted">It has not run yet.</span>}</section>)}
      {!data.automations.length && <section className="panel panel-pad row"><span>None yet. Build your own, or start from a ready-made one.</span><span className="spacer" /><button className="btn small" onClick={() => setTab("ready")}>See ready-made ones</button></section>}</div>}
  </>;
}

function Builder({ data, start, done }: { data: any; start: any; done: (made: boolean) => void }) {
  const [form, setForm] = useState<any>(start);
  const [result, setResult] = useState<any>(null);
  const [error, setError] = useState("");
  const [who, setWho] = useState("EMP-3310");
  const [tried, setTried] = useState<any>(null);
  const change = (next: any) => { setForm(next); setResult(null); setTried(null); };
  const keep = (part: string, value: string) => change({ ...form, only_for: { ...form.only_for, [part]: value ? [value] : [] } });
  const setStep = (n: number, part: Partial<Step>) => change({ ...form, steps: form.steps.map((s: Step, i: number) => (i === n ? { ...s, ...part } : s)) });
  const send = async (path: string) => { try { const r = await api.post<any>(path, form); setError(""); return r; } catch (e: any) { setError(e.message); setResult(null); return null; } };
  return <section className="panel panel-pad stack time-fix auto-build"><label>Name<input autoFocus maxLength={40} value={form.name} onChange={(e) => change({ ...form, name: e.target.value })} /></label>
    <div className="auto-box"><label>When this happens<select value={form.event} onChange={(e) => change({ ...form, event: e.target.value })}><option value="">Choose</option>{Object.entries(data.events).map(([id, l]) => <option key={id} value={id}>{l as string}</option>)}</select></label></div>
    <div className="auto-box row">{data.parts.map((p: any) => <label key={p.id} style={{ flex: 1 }}>Only for this {p.label.toLowerCase()}<select value={form.only_for?.[p.id]?.[0] || ""} onChange={(e) => keep(p.id, e.target.value)}><option value="">Everyone</option>{p.choices.map((c: any) => <option key={c.id} value={c.id}>{c.name}</option>)}</select></label>)}</div>
    {form.steps.map((s: Step, n: number) => <div key={n} className="stack"><ArrowDown size={18} className="auto-arrow" aria-hidden /><div className="auto-box stack"><div className="row"><label style={{ flex: 1 }}>{n ? "And then" : "Do this"}<select value={s.kind} onChange={(e) => setStep(n, { kind: e.target.value })}>{Object.entries<any>(data.steps).map(([id, x]) => <option key={id} value={id}>{x.label}</option>)}</select></label>
      {s.kind === "task" && <label style={{ flex: 1 }}>Who<select value={s.team} onChange={(e) => setStep(n, { team: e.target.value })}>{Object.entries(data.teams).map(([id, l]) => <option key={id} value={id}>{l as string}</option>)}</select></label>}
      {form.steps.length > 1 && <button className="btn small ghost" aria-label={`Remove step ${n + 1}`} onClick={() => change({ ...form, steps: form.steps.filter((_: Step, i: number) => i !== n) })}><X size={15} /></button>}</div>
      <label>{data.steps[s.kind].words}<input maxLength={300} value={s.words} onChange={(e) => setStep(n, { words: e.target.value })} /></label></div></div>)}
    {form.steps.length < data.limits.most_steps && <div><button className="btn small" onClick={() => change({ ...form, steps: [...form.steps, { kind: "message", words: "", team: "hr_ops" }] })}><Plus size={14} aria-hidden /> Add a step</button></div>}
    <p className="small muted" style={{ margin: 0 }}>The person's name is added for you. If a step fails, HR gets it in Approvals.</p>
    <div className="auto-box stack"><div className="row" style={{ alignItems: "end" }}><label style={{ flex: 1 }}>Try it on somebody first<select value={who} onChange={(e) => { setWho(e.target.value); setTried(null); }}>{data.people.map((p: any) => <option key={p.id} value={p.id}>{p.name}</option>)}</select></label>
      <button className="btn" onClick={async () => { try { setTried(await api.post("/api/automations/try", { ...form, person_id: who })); setError(""); } catch (e: any) { setTried(null); setError(e.message); } }}>Try it</button></div>
      {tried && (tried.starts ? <div className="notice"><b>For {tried.person}, this would happen:</b><ol className="auto-steps">{tried.steps.map((s: any, n: number) => <li key={n}>{s.label}, to {s.to}: {s.words}</li>)}</ol><span className="small">Nothing has been sent.</span></div> : <div className="notice">Nothing would happen for {tried.person}. This one is only for {tried.only_for}.</div>)}</div>
    {error && <div className="refusal small">{error}</div>}
    {result && <div className={result.ok ? "notice" : "refusal"}>{result.ok ? "It passes every check a process has to pass." : result.errors.join(" ")}{result.ok && <details><summary>See the process file it makes</summary><pre className="auto-file">{result.yaml}</pre></details>}</div>}
    <div className="row"><button className="btn" onClick={async () => setResult(await send("/api/automations/check"))}>Check it</button><button className="btn primary" onClick={async () => { if (await send("/api/automations")) done(true); }}>Turn it on</button><button className="btn ghost" onClick={() => done(false)}>Cancel</button></div></section>;
}

function Ready({ data, use }: { data: any; use: (x: any) => void }) {
  return <div className="story-cards">{data.ready_made.map((x: any) => <section key={x.name} className="panel panel-pad stack"><h2 style={{ margin: 0 }}>{x.name}</h2><p className="small" style={{ margin: 0 }}><b>When:</b> {data.events[x.event]}</p>
    <ol className="auto-steps small">{x.steps.map((s: Step, n: number) => <li key={n}><b>{data.steps[s.kind].label}:</b> {s.words}</li>)}</ol><div><button className="btn small" onClick={() => use(x)}>Use this</button></div></section>)}</div>;
}

function Systems({ systems: all }: { systems: any[] }) {
  const [find, setFind] = useState("");
  const systems = all.filter((s) => `${s.name} ${s.about} ${s.actions.map((a: any) => a.name).join(" ")}`.replace(/[._]/g, " ").toLowerCase().includes(find.trim().toLowerCase()));
  return <><div className="time-fix" style={{ maxWidth: 420, marginBottom: 12 }}><input type="search" aria-label="Find a system or something it can do" placeholder="Find a system or something it can do" value={find} onChange={(e) => setFind(e.target.value)} /></div>{!systems.length && <div className="empty">No system matches that.</div>}<p className="small muted">In this demo every system is a stand-in. Nothing leaves the app. A real one is added as one folder under <code>connectors/</code>.</p>
    <div className="story-cards">{systems.map((s) => <section key={s.name} className="panel panel-pad stack"><div className="row"><Plug size={18} aria-hidden /><h2 style={{ margin: 0 }}>{humanize(s.name.replace(/[._]/g, " "))}</h2><span className="spacer" /><span className={`tag ${s.state === "closed" ? "ok" : "warn"}`}>{s.state === "closed" ? "Working" : "Paused after failures"}</span></div>
      <p className="small" style={{ margin: 0 }}>{s.about}</p><ul className="auto-actions">{s.actions.map((a: any) => <li key={a.name}>{humanize(a.name)}<span className="small muted">{!a.changes ? " reads only" : a.undo ? " can be undone" : a.final ? " cannot be undone" : ""}</span></li>)}</ul>
      <p className="small muted" style={{ margin: 0 }}>{s.calls} {s.calls === 1 ? "call" : "calls"}{s.failed ? `, ${s.failed} failed` : ""}. {s.used_by.length ? `Used by ${s.used_by.filter((u: string) => !u.startsWith("auto_")).map((u: string) => humanize(u).toLowerCase()).join(", ")}.` : "Used directly by pages."}</p></section>)}</div></>;
}

// A key lets another system read a few totals. It is shown once, so the page says so before and after.
function Keys() {
  const { toast } = useApp();
  const [data, reload, failed] = usePoll<any>("/api/outside/keys", 10000);
  const [form, setForm] = useState<{ name: string; reads: string[]; days: number }>({ name: "", reads: [], days: 30 });
  const [made, setMade] = useState("");
  const [error, setError] = useState("");
  if (failed) return <div className="refusal">{failed}</div>;
  if (!data) return <div className="empty">Loading keys…</div>;
  const make = async () => { try { const r = await api.post<any>("/api/outside/keys", form); setMade(r.new_key); setError(""); setForm({ name: "", reads: [], days: 30 }); reload(); } catch (e: any) { setError(e.message); } };
  const off = async (id: string) => { try { await api.post(`/api/outside/keys/${id}/off`, {}); toast("That key no longer works."); reload(); } catch (e: any) { toast(e.message); } };
  const pick = (id: string, yes: boolean) => setForm({ ...form, reads: yes ? [...form.reads, id] : form.reads.filter((r) => r !== id) });
  const STATE: Record<string, string> = { on: "Working", off: "Switched off", ended: "Ended" };
  return <div className="stack" style={{ gap: 16 }}>
    {made && <section className="notice stack"><b>Copy this key now. It is not shown again.</b><code className="key-text">{made}</code><div className="row"><button className="btn small" onClick={() => navigator.clipboard.writeText(made).then(() => toast("Copied."), () => toast("Please select the key and copy it."))}>Copy</button><button className="btn small ghost" onClick={() => setMade("")}>I have saved it</button></div></section>}
    <section className="panel panel-pad stack time-fix"><div><h2 style={{ margin: 0 }}>Give a system a key</h2><p className="small muted" style={{ margin: "4px 0 0" }}>It can read the totals you tick. It never gets names, pay or anything about one person, and it cannot change anything.</p></div>
      <div className="row" style={{ alignItems: "end" }}><label style={{ flex: 2 }}>Which system<input maxLength={data.limits.longest_name} placeholder="Office planning tool" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></label>
        <label style={{ flex: 1 }}>Days it lasts<input type="number" min={1} max={data.limits.longest_days} value={form.days} onChange={(e) => setForm({ ...form, days: Number(e.target.value) })} /></label></div>
      <fieldset className="key-reads"><legend>What it can read</legend>{Object.entries(data.reads).map(([id, label]) => <label key={id} className="pay-choice"><input type="checkbox" checked={form.reads.includes(id)} onChange={(e) => pick(id, e.target.checked)} />{label as string}</label>)}</fieldset>
      {error && <div className="refusal small">{error}</div>}<div><button className="btn primary" disabled={!form.name.trim() || !form.reads.length} onClick={make}>Make the key</button></div></section>
    {data.keys.map((key: any) => <section key={key.id} className="panel panel-pad row"><div><b>{key.name}</b> <span className={`tag ${key.state === "on" ? "ok" : ""}`}>{STATE[key.state]}</span>
      <div className="small muted">Reads: {key.reads.join(", ").toLowerCase()}. Until {new Date(`${key.last_day}T00:00:00`).toLocaleDateString("en-IN", { day: "numeric", month: "long" })}. Made by {key.by_name}.</div>
      <div className="small muted">{key.calls ? `${key.calls} ${key.calls === 1 ? "call" : "calls"}${key.refused ? `, ${key.refused} refused` : ""}. Last on ${when(key.last)}.` : "Not used yet."}</div></div><span className="spacer" />{key.state === "on" && <button className="btn small" onClick={() => off(key.id)}>Switch off</button>}</section>)}
    <details className="small"><summary>How the other system uses it</summary><pre className="auto-file">{`GET ${location.origin}/api/outside/read/people_by_department\nX-Api-Key: the key`}</pre></details></div>;
}
