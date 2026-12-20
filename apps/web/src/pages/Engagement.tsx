import { useState } from "react";
import { Frown, Meh, Smile } from "lucide-react";
import { api } from "../api";
import { useApp } from "../context";
import { usePoll } from "../hooks";
import { t as say } from "../languages";

// Engagement: closed pulse surveys read by theme, and the plans that follow. Every number comes from the server.
const LEVEL: Record<string, string> = { look_here: "seal", fine: "", strong: "ok" };
const MOODS: [string, string, any][] = [["favourable", "Favourable", Smile], ["neutral", "In between", Meh], ["unfavourable", "Unfavourable", Frown]];
const day = (d: string) => new Date(`${d}T00:00:00`).toLocaleDateString("en-IN", { day: "numeric", month: "short" });
const month = (m: string) => new Date(`${m}-01T00:00:00`).toLocaleDateString("en-IN", { month: "short", year: "2-digit" });
const total = (split: any) => split.favourable + split.neutral + split.unfavourable;

export default function Engagement() {
  const [data, reload, error] = usePoll<any>("/api/engagement", 0);
  const [tab, setTab] = useState("overview");
  const [theme, setTheme] = useState("");
  const [draft, setDraft] = useState<any>(null);
  if (error) return <div className="refusal">{error}</div>;
  if (!data) return <div className="empty">Adding up the surveys…</div>;
  const head = (text: string) => <div className="page-head"><h1>{say("Engagement")}</h1><p>{text}</p></div>;
  if (!data.hr) return <>{head("Plans HR has asked you to lead after a survey.")}<Plans data={data} reload={reload} /></>;
  const plan = (first: any = {}) => { setDraft(first); setTab("plans"); };
  const chosen = data.themes.find((t: any) => t.id === theme) || data.themes[0];
  return (
    <>
      {head("How people feel, from surveys that have closed. Scores are plain averages; AI is not used. A group shows only once enough people have answered.")}
      <div className="tabs" role="tablist">{[["overview", "Overview"], ["themes", "Themes"], ["heatmap", "Heatmap"], ["taking-part", "Taking part"], ["plans", `Action plans (${data.plans.length})`]].map(([id, label]) =>
        <button key={id} role="tab" aria-selected={tab === id} className={tab === id ? "active" : ""} onClick={() => setTab(id)}>{label}</button>)}</div>
      {tab === "plans" ? <div className="split main-first"><Plans data={data} reload={reload} /><MakePlan key={JSON.stringify(draft)} data={data} first={draft || {}} reload={reload} /></div>
        : data.index === null ? <div className="empty">No closed survey has {data.k_min} answers yet. Start one in Pulse surveys with a suggested question.</div>
        : tab === "overview" ? <Overview data={data} open={(id) => { setTheme(id); setTab("themes"); }} plan={plan} />
        : tab === "themes" ? <Themes data={data} chosen={chosen} pick={setTheme} plan={plan} />
        : tab === "heatmap" ? <Heatmap data={data} open={(id) => { setTheme(id); setTab("themes"); }} />
        : <TakingPart data={data} />}
    </>
  );
}

function Split({ split }: { split: any }) {
  const all = total(split), share = (m: string) => Math.round((100 * split[m]) / all);
  return <div className="mood-split"><div role="img" aria-label={MOODS.map(([m, label]) => `${label} ${share(m)}%`).join(", ")}>{MOODS.map(([m]) => <i key={m} className={m} style={{ width: `${(100 * split[m]) / all}%` }} />)}</div>
    <span className="small muted">{share("favourable")}% favourable, {share("unfavourable")}% unfavourable</span></div>;
}

function Overview({ data, open, plan }: { data: any; open: (id: string) => void; plan: (first?: any) => void }) {
  const low = data.themes.slice(0, 3), strong = data.themes.slice(3).slice(-3).reverse();
  const list = (title: string, rows: any[], plans = false) => <section className="panel"><h2 className="panel-pad" style={{ margin: 0 }}>{title}</h2><table className="t"><tbody>{rows.map((t) =>
    <tr key={t.id}><td><button className="linkish" onClick={() => open(t.id)}>{t.label}</button></td><td className="num"><b>{t.average.toFixed(2)}</b></td>{plans && <td className="num"><button className="btn small ghost" aria-label={`Make a plan for ${t.label}`} onClick={() => plan({ theme: t.id })}>Plan</button></td>}</tr>)}</tbody></table></section>;
  const under = data.plans.filter((p: any) => p.status === "doing").length, late = data.plans.filter((p: any) => p.late).length;
  return (
    <div className="split main-first"><div className="stack" style={{ gap: 16 }}>
      <section className="panel panel-pad engage-top"><div><span className="muted">Engagement index</span><div className="engage-index">{data.index.toFixed(2)}</div><span className="small muted">out of {data.out_of}</span>
        <div className="row" style={{ marginTop: 14, gap: 18 }}>{MOODS.map(([m, label, Face]) => <span key={m} className={`mood ${m}`}><Face size={26} aria-hidden /><b>{label}</b><span className="small muted">{data.split[m]} answers</span></span>)}</div></div>
        <Trend rows={data.trend} max={data.out_of} /></section>
      <section className="panel panel-pad"><h2 style={{ marginTop: 0 }}>Themes</h2><div className="theme-bars">{data.themes.map((t: any) => <button key={t.id} onClick={() => open(t.id)}><span>{t.label}</span><span className="leave-bar"><i style={{ width: `${(100 * t.average) / data.out_of}%` }} /></span><b>{t.average.toFixed(2)}</b></button>)}</div></section></div>
      <div className="stack" style={{ gap: 16 }}>
        <section className="panel panel-pad"><h2 style={{ marginTop: 0 }}>Action plans</h2><div className="row" style={{ gap: 22 }}>{[[data.plans.length, "in all"], [under, "under way"], [late, "late"]].map(([n, label]) => <span key={label}><b style={{ fontSize: 24, display: "block" }}>{n}</b><span className="small muted">{label}</span></span>)}</div>
          <div style={{ marginTop: 14 }}><button className="btn primary" onClick={() => plan()}>Make an action plan</button></div></section>
        {list("Lowest", low, true)}{strong.length > 0 && list("Highest", strong)}</div></div>
  );
}

function Trend({ rows, max }: { rows: any[]; max: number }) {
  const x = (i: number) => (rows.length === 1 ? 160 : 24 + (i * 272) / (rows.length - 1)), y = (v: number) => 110 - (95 * (v - 1)) / (max - 1);
  return <figure className="engage-trend"><figcaption className="small muted">Month by month. Different groups may have been asked each month.</figcaption>
    <svg viewBox="0 0 320 136" role="img" aria-label={rows.map((r) => `${month(r.month)} ${r.index}`).join(", ")}>
      {[1, 3, 5].map((v) => <g key={v}><line x1="16" x2="312" y1={y(v)} y2={y(v)} stroke="var(--line)" /><text x="0" y={y(v) + 4}>{v}</text></g>)}
      <polyline points={rows.map((r, i) => `${x(i)},${y(r.index)}`).join(" ")} fill="none" stroke="var(--ink)" strokeWidth="2" />
      {rows.map((r, i) => <g key={r.month}><circle cx={x(i)} cy={y(r.index)} r="4" fill="var(--ink)"><title>{r.groups.join(", ")}</title></circle><text x={x(i)} y={y(r.index) - 9} textAnchor="middle">{r.index.toFixed(2)}</text><text x={x(i)} y="131" textAnchor="middle">{month(r.month)}</text></g>)}</svg></figure>;
}

function Themes({ data, chosen, pick, plan }: { data: any; chosen: any; pick: (id: string) => void; plan: (first?: any) => void }) {
  const plans = data.plans.filter((p: any) => p.theme === chosen.id);
  return (
    <div className="split ticket-split"><div className="panel ticket-list">{data.themes.map((t: any) => <button key={t.id} className={t === chosen ? "active" : ""} onClick={() => pick(t.id)}><b>{t.label}</b><span><span className={`tag ${LEVEL[t.level]}`}>{t.average.toFixed(2)}{t.level === "look_here" && ", look here"}</span></span></button>)}</div>
      <section className="panel panel-pad stack" style={{ gap: 16 }}><div className="row"><h2 style={{ margin: 0 }}>{chosen.label}</h2><span className="spacer" /><b style={{ fontSize: 24 }}>{chosen.average.toFixed(2)}</b></div>
        {chosen.questions.map((q: any) => <div key={q.question} className="engage-q"><div><b>{q.question}</b><div className="small muted">{q.answers} answers</div></div><b>{q.average.toFixed(2)}</b><Split split={q.split} /></div>)}
        <div><h3 style={{ margin: "0 0 6px", fontSize: 16 }}>Steps that often help</h3>{chosen.steps.map((s: string) => <div key={s} className="row engage-step"><span>{s}</span><span className="spacer" /><button className="btn small ghost" onClick={() => plan({ theme: chosen.id, step: s })}>Use this</button></div>)}</div>
        {plans.length > 0 && <div className="small muted">{plans.length} {plans.length === 1 ? "plan" : "plans"} for this theme already.</div>}</section></div>
  );
}

function Heatmap({ data, open }: { data: any; open: (id: string) => void }) {
  return (
    <section className="panel" style={{ overflowX: "auto" }}><table className="t heat"><thead><tr><th>Group</th><th>Overall</th>{data.themes.map((t: any) => <th key={t.id}><button className="linkish" onClick={() => open(t.id)}>{t.label}</button></th>)}</tr></thead>
      <tbody>{data.groups.map((g: any) => <tr key={g.id}><td><b>{g.name}</b><div className="small muted">{g.survey}</div></td><td><b>{g.index.toFixed(2)}</b></td>{data.themes.map((t: any) => { const c = g.themes[t.id]; return <td key={t.id} className={c ? `heat-${c.level}` : "muted"}>{c ? c.average.toFixed(2) : "Not asked"}</td>; })}</tr>)}</tbody></table>
      <p className="small muted panel-pad" style={{ margin: 0 }}>The latest closed survey of each group. Groups with fewer than {data.k_min} answers are left out. Job titles and length of service are never used to split people, because together they can point at one person.</p></section>
  );
}

function TakingPart({ data }: { data: any }) {
  return (
    <section className="panel"><table className="t"><thead><tr><th>Group</th><th>Survey</th><th>Answered</th><th /></tr></thead><tbody>{data.groups.map((g: any) => <tr key={g.id}><td><b>{g.name}</b></td><td>{g.survey}<div className="small muted">Closed {day(g.closed_on)}</div></td><td className="num">{g.answered} of {g.asked}</td>
      <td style={{ width: "35%" }}><div className="leave-bar"><i style={{ width: `${(100 * g.answered) / g.asked}%` }} /></div></td></tr>)}</tbody></table><p className="small muted panel-pad" style={{ margin: 0 }}>The second number is how many people are in the group today. Who answered is never shown.</p></section>
  );
}

function Plans({ data, reload }: { data: any; reload: () => void }) {
  const { toast } = useApp();
  const move = async (id: string, status: string) => { try { await api.post(`/api/engagement/plans/${id}`, { status }); toast("Saved."); } catch (e: any) { toast(e.message); } reload(); };
  if (!data.plans.length) return <div className="empty">{data.hr ? "No plans yet." : "You have no plans to lead right now."}</div>;
  return (
    <section className="panel"><table className="t"><thead><tr><th>What will be done</th><th>Owner</th><th>By</th><th>Where it is</th></tr></thead><tbody>{data.plans.map((p: any) => <tr key={p.id}><td><b>{p.step}</b><div className="small muted">{p.label}, {p.audience}</div></td><td>{p.yours ? "You" : p.owner}</td>
      <td>{day(p.due)} {p.late && <span className="tag seal">Late</span>}</td><td><select aria-label={`Where "${p.step}" is`} value={p.status} onChange={(e) => move(p.id, e.target.value)}>{Object.entries(data.statuses).map(([id, l]) => <option key={id} value={id}>{l as string}</option>)}</select></td></tr>)}</tbody></table></section>
  );
}

function MakePlan({ data, first, reload }: { data: any; first: any; reload: () => void }) {
  const { toast } = useApp();
  const [form, setForm] = useState({ theme: first.theme || data.themes?.[0]?.id || data.all_themes[0].id, group: "", step: first.step || "", owner_id: "", due: "" });
  const [error, setError] = useState("");
  const set = (field: string) => (e: any) => setForm({ ...form, [field]: e.target.value });
  const steps = data.all_themes.find((t: any) => t.id === form.theme).steps;
  const send = async () => {
    const [audience_kind, audience_id] = form.group.split(":");
    try { await api.post("/api/engagement/plans", { ...form, audience_kind, audience_id }); toast("Plan made."); setForm({ ...form, step: "" }); setError(""); reload(); } catch (e: any) { setError(e.message); }
  };
  return (
    <section className="panel panel-pad stack time-fix"><h2 style={{ margin: 0, fontSize: 18 }}>Make an action plan</h2>
      <label>Theme<select value={form.theme} onChange={set("theme")}>{data.all_themes.map((t: any) => <option key={t.id} value={t.id}>{t.label}</option>)}</select></label>
      <label>For<select value={form.group} onChange={set("group")}><option value="">Choose a group</option>{data.audiences.map((a: any) => <option key={a.id} value={`${a.kind}:${a.id}`}>{a.name}</option>)}</select></label>
      <label>What will be done<input list="engage-steps" maxLength={200} value={form.step} onChange={set("step")} /><datalist id="engage-steps">{steps.map((s: string) => <option key={s} value={s} />)}</datalist></label>
      <label>Owner<select value={form.owner_id} onChange={set("owner_id")}><option value="">Choose a team leader</option>{data.leaders.map((p: any) => <option key={p.id} value={p.id}>{p.name}</option>)}</select></label>
      <label>By<input type="date" min={data.today} value={form.due} onChange={set("due")} /></label>
      {error && <div className="refusal small">{error}</div>}<div><button className="btn primary" disabled={!form.group || !form.step.trim() || !form.owner_id || !form.due} onClick={send}>Make the plan</button></div></section>
  );
}
