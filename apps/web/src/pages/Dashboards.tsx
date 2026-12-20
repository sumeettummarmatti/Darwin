import { t as say } from "../languages";
import { useState } from "react";
import { BriefcaseBusiness, CircleHelp, Clock, Goal, DoorOpen, HandHeart, PalmtreeIcon, Plus, UserPlus, UsersRound, Wallet, Workflow, X } from "lucide-react";
import { api } from "../api";
import { useApp } from "../context";
import { usePoll } from "../hooks";
import { Bars } from "./Stories";

// Dashboards: charts from the standard reports on one page, shared or sent regularly. The server works out every chart for whoever reads it.
const nice = (d: string) => new Date(d.length > 10 ? d : `${d}T00:00:00`).toLocaleDateString("en-IN", { weekday: "short", day: "numeric", month: "long" });

export default function Dashboards() {
  const { toast } = useApp();
  const [open, setOpen] = useState("");
  const [copy, setCopy] = useState("");
  const [data, reload, failed] = usePoll<any>(`/api/dashboards${open ? `?open=${open}` : ""}`, 20000);
  const [name, setName] = useState<string | null>(null);
  const [panel, setPanel] = useState("");
  if (failed) return <div className="refusal">{failed}</div>;
  if (!data) return <div className="empty">Working out the charts…</div>;
  const d = data.open;
  const received = data.received.find((r: any) => r.id === copy);
  const change = async (body: any) => { try { await api.post(`/api/dashboards/${d.id}`, body); if (body.what === "delete") setOpen(""); reload(); return true; } catch (e: any) { toast(e.message); return false; } };
  const make = async () => { try { const r = await api.post<any>("/api/dashboards", { name }); setName(null); setCopy(""); setOpen(r.open.id); setPanel("add"); reload(); } catch (e: any) { toast(e.message); } };
  // A copy holds the same questions, so it can be changed, shared and sent like any other.
  const copyOver = async (from: any) => {
    try {
      const r = await api.post<any>("/api/dashboards", { name: `${from.name} (mine)` });
      for (const spec of from.specs) await api.post(`/api/dashboards/${r.open.id}`, { what: "add", spec });
      setOpen(r.open.id); reload(); toast("Copied. You can change this one.");
    } catch (e: any) { toast(e.message); }
  };
  return <>
    <div className="page-head"><h1>{say("My dashboards")}</h1><p>Open a ready-made one, or put your own charts on one page. Whoever you share with sees only the people and departments they look after.</p></div>
    {!open && !received ? <Gallery data={data} open={setOpen} /> : <button className="btn small ghost" style={{ marginBottom: 12 }} onClick={() => { setOpen(""); setCopy(""); }}>All dashboards</button>}
    <div className="split handbook">
      <section className="panel"><nav aria-label="Dashboards">
        {data.dashboards.map((x: any) => <button key={x.id} className={!received && d?.id === x.id ? "active" : ""} aria-current={!received && d?.id === x.id} onClick={() => { setOpen(x.id); setCopy(""); setPanel(""); }}><span>{x.name}{!x.mine && <span className="small muted"> from {x.by_name}</span>}</span></button>)}
        {name === null ? <button onClick={() => setName("")}><span className="row"><Plus size={15} aria-hidden /> New dashboard</span></button>
          : <form className="stack time-fix panel-pad" onSubmit={(e) => { e.preventDefault(); make(); }}><input autoFocus aria-label="Name of the dashboard" placeholder="Name" maxLength={60} value={name} onChange={(e) => setName(e.target.value)} /><div className="row"><button className="btn small primary" disabled={name.trim().length < 3}>Make it</button><button type="button" className="btn small ghost" onClick={() => setName(null)}>Cancel</button></div></form>}
        {data.received.length > 0 && <h3 className="dash-received">Sent to you</h3>}
        {data.received.map((r: any) => <button key={r.id} className={copy === r.id ? "active" : ""} aria-current={copy === r.id} onClick={() => setCopy(r.id)}><span>{r.name}<span className="small muted"> {nice(r.due_on)}</span></span></button>)}</nav></section>
      <div className="stack" style={{ gap: 16 }}>
        {received ? <><div><h2 style={{ margin: 0 }}>{received.name}</h2><p className="small muted" style={{ margin: "4px 0 0" }}>Sent by {received.by_name} for {nice(received.due_on)}. The numbers are from {nice(received.at)}.</p></div><Charts charts={received.charts} /></>
          : !d ? <div className="empty">No dashboards yet. Make one and add your first chart.</div> : <>
            <div className="row"><div><h2 style={{ margin: 0 }}>{d.name}</h2><span className="small muted">{d.ready_made ? "Ready-made. It shows the people and departments you look after" : d.mine ? d.shared ? "Shared with everyone who may open reports" : "Only you see this" : `Made by ${d.by_name}`}{d.send && `. Sent ${d.send.every === "week" ? `every ${data.weekdays[d.send.day]}` : `on day ${d.send.day} of every month`}, next ${nice(d.send.next_on)}`}</span></div><span className="spacer" />
              {d.ready_made && <button className="btn small" onClick={() => copyOver(d)}>Make my own copy</button>}
              {d.mine && <><button className="btn small" aria-expanded={panel === "add"} onClick={() => setPanel(panel === "add" ? "" : "add")}>Add a chart</button><button className="btn small" aria-expanded={panel === "send"} onClick={() => setPanel(panel === "send" ? "" : "send")}>Send regularly</button><button className="btn small" onClick={() => change({ what: "share", on: !d.shared })}>{d.shared ? "Stop sharing" : "Share"}</button><button className="btn small ghost" onClick={() => change({ what: "delete" })}>Delete</button></>}</div>
            {d.mine && panel === "add" && <AddChart data={data} change={change} />}
            {d.mine && panel === "send" && <Send key={d.id} data={data} d={d} change={change} done={() => setPanel("")} />}
            {d.charts.length ? <Charts charts={d.charts} remove={d.mine ? (chart) => change({ what: "remove", chart }) : undefined} /> : <div className="empty">No charts here yet.</div>}</>}
      </div></div></>;
}

function Gallery({ data, open }: { data: any; open: (id: string) => void }) {
  return <section style={{ marginBottom: 20 }}><h2 style={{ margin: "0 0 10px" }}>Ready-made</h2><div className="journey-cards">{data.ready_made.map((r: any) =>
    <button key={r.id} className="journey-card pictured" onClick={() => open(r.id)}><Picture id={r.id} /><b>{r.title}</b><span>{r.about}</span><span className="small">{r.charts} charts</span></button>)}</div><h2 style={{ margin: "22px 0 0" }}>Yours and shared with you</h2></section>;
}

function Charts({ charts, remove }: { charts: any[]; remove?: (n: number) => void }) {
  return <div className="story-cards">{charts.map((c, n) => { const bars = c.bars.filter((b: any) => b.value !== null); const hidden = c.bars.length - bars.length; return <section key={n} className="panel panel-pad"><div className="row"><h2 style={{ margin: 0 }}>{c.title}</h2><span className="spacer" />{remove && <button className="btn small ghost" aria-label={`Remove ${c.title}`} onClick={() => remove(n)}><X size={15} /></button>}</div>
    {c.measure && <p className="small muted" style={{ margin: "4px 0 10px" }}>{c.measure}</p>}{bars.length > 0 && <Bars bars={bars} unit={c.unit} />}{hidden > 0 && <p className="small">{hidden} {hidden === 1 ? "group is" : "groups are"} too small to show.</p>}<p className="small muted">{c.note}</p></section>; })}</div>;
}

function AddChart({ data, change }: { data: any; change: (b: any) => Promise<boolean> }) {
  const [report, setReport] = useState("headcount");
  const dims: string[] = data.reports[report]?.dimensions || [];
  const [by, setBy] = useState("department");
  return <section className="panel panel-pad stack time-fix"><div className="row dash-form"><label>Report<select value={report} onChange={(e) => setReport(e.target.value)}>{Object.entries<any>(data.reports).map(([id, r]) => <option key={id} value={id}>{r.title}</option>)}</select></label>
    {dims.length > 0 && <label>Compare by<select value={by} onChange={(e) => setBy(e.target.value)}>{dims.map((x) => <option key={x} value={x}>{x[0].toUpperCase() + x.slice(1)}</option>)}</select></label>}
    <button className="btn primary" onClick={() => change({ what: "add", spec: { report, group_by: dims.includes(by) ? by : null, filters: {} } })}>Add</button></div>
    {data.saved.length > 0 && <div className="row"><span className="small muted">Your saved reports:</span>{data.saved.map((s: any) => <button key={s.name} className="btn small" onClick={() => change({ what: "add", spec: s.spec })}>{s.name}</button>)}</div>}</section>;
}

function Send({ data, d, change, done }: { data: any; d: any; change: (b: any) => Promise<boolean>; done: () => void }) {
  const [form, setForm] = useState<any>({ every: d.send?.every || "week", day: d.send?.day || 1, people: d.send?.people || [] });
  const pick = (id: string) => setForm({ ...form, people: form.people.includes(id) ? form.people.filter((p: string) => p !== id) : [...form.people, id] });
  const days: [string, string][] = form.every === "week" ? Object.entries(data.weekdays) : Array.from({ length: 28 }, (_, n) => [String(n + 1), `Day ${n + 1}`]);
  return <section className="panel panel-pad stack time-fix"><div className="row dash-form"><label>How often<select value={form.every} onChange={(e) => setForm({ ...form, every: e.target.value, day: 1 })}>{Object.entries(data.every).map(([id, l]) => <option key={id} value={id}>{l as string}</option>)}</select></label><label>On<select value={form.day} onChange={(e) => setForm({ ...form, day: Number(e.target.value) })}>{days.map(([id, l]) => <option key={id} value={id}>{l}</option>)}</select></label></div>
    <fieldset className="dash-people"><legend>To</legend>{data.people.map((p: any) => <label key={p.id} className="pay-choice small"><input type="checkbox" checked={form.people.includes(p.id)} onChange={() => pick(p.id)} />{p.name}</label>)}</fieldset>
    <p className="small muted" style={{ margin: 0 }}>It arrives on their My dashboards page. Each person gets the numbers they are allowed to see.</p>
    <div className="row"><button className="btn primary" disabled={!form.people.length} onClick={async () => { if (await change({ what: "send", ...form })) done(); }}>Save</button>{d.send && <button className="btn" onClick={async () => { if (await change({ what: "stop" })) done(); }}>Stop sending</button>}</div></section>;
}

const PICTURES: Record<string, any> = { hiring: BriefcaseBusiness, pay: Wallet, people: UsersRound, turnover: DoorOpen, leave: PalmtreeIcon, attendance: Clock, performance: Goal, joiners: UserPlus, helpdesk: CircleHelp, thanks: HandHeart, work: Workflow };
function Picture({ id }: { id: string }) { const Icon = PICTURES[id.replace("ready:", "")] || UsersRound; return <i aria-hidden><Icon size={30} strokeWidth={1.6} /></i>; }
