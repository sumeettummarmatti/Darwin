import { t as say } from "../languages";
import { useState } from "react";
import { Award, Gift, Medal } from "lucide-react";
import { api } from "../api";
import { useApp } from "../context";
import { usePoll } from "../hooks";

// Awards: what you have earned, nominating someone, and, for HR, choosing winners and handing over gifts.
const newKey = () => `aw-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;

export default function Awards() {
  const { toast, go } = useApp();
  const [data, reload, error] = usePoll<any>("/api/awards", 10000);
  if (error) return <div className="refusal">{error}</div>;
  if (!data) return <div className="empty">Loading awards…</div>;
  const send = async (path: string, body: any, said: string) => { try { await api.post(`/api/awards/${path}`, body); toast(said); reload(); return ""; } catch (e: any) { return e.message as string; } };
  const act = async (path: string, body: any, said: string) => { const problem = await send(path, body, said); if (problem) toast(problem); };
  const mine = data.mine;
  return (
    <>
      <div className="page-head"><h1>{say("Awards")}</h1><p>Every thank-you you receive adds {data.points.a_thanks} points, and an award adds {data.points.an_award}. Points never count towards ratings or pay.</p></div>
      <div className="feed"><div className="stack">
        <section className="panel panel-pad"><h2>Your badges</h2>{mine.badges.length ? <div className="badge-row">{mine.badges.map((b: any) => <div key={b.label} className={`badge ${b.level}`}><i><Medal size={26} aria-hidden /></i><b>{b.label}</b><span className="small muted">{b.count} {b.count === 1 ? "time" : "times"}, {b.level}</span></div>)}</div>
          : <p className="muted">No badges yet. They appear when a colleague thanks you on <button className="linkish" onClick={() => go("together")}>Together</button>.</p>}
          {mine.awards.map((a: any) => <p key={a.quarter + a.award}><Award size={16} aria-hidden /> <b>{a.label}</b>, {a.quarter}</p>)}</section>
        {data.can_choose && <section className="panel panel-pad"><h2>Nominations to choose from, {data.quarter}</h2>{data.open.length ? data.open.map((n: any) => <div key={n.id} className="row award-row"><div><b>{n.name}</b> <span className="muted">for {n.award}</span><div>{n.reason}</div><div className="small muted">Nominated by {n.by}</div></div><span className="spacer" />{n.yours ? <span className="small muted">Somebody else in HR chooses this one</span> : <button className="btn small" onClick={() => act("choose", { id: n.id }, `${n.name} wins ${n.award}.`)}>Choose as winner</button>}</div>) : <p className="muted">Nothing to choose right now.</p>}</section>}
        {data.can_choose && data.to_hand_over.length > 0 && <section className="panel panel-pad"><h2>Gifts to hand over</h2>{data.to_hand_over.map((g: any) => <div key={g.id} className="row award-row"><span><b>{g.label}</b> for {g.name}</span><span className="spacer" /><button className="btn small" onClick={() => act("handed-over", { id: g.id }, "Marked as handed over.")}>Handed over</button></div>)}</section>}
        <section className="panel panel-pad"><h2>Winners</h2>{data.winners.length ? data.winners.map((w: any) => <div key={w.quarter + w.award} className="award-row"><b>{w.name}</b> <span className="muted">{w.award}, {w.quarter}</span><div>{w.reason}</div></div>) : <p className="muted">No winners yet this year. Nominations for {data.quarter} are open.</p>}</section>
          <section className="panel panel-pad"><h2>Thanks this quarter</h2>{data.activity.length ? <>
            <div className="grid2-even"><div><Most title="Received the most" rows={data.received_most} /></div><div><Most title="Gave the most" rows={data.gave_most} /></div></div>
            <h3>Latest</h3>{data.activity.map((a: any, n: number) => <p key={n} className="small" style={{ margin: "6px 0 0" }}><b>{a.by}</b> thanked <b>{a.to}</b>. {a.for}</p>)}</> : <p className="muted">Nobody has thanked anyone yet this quarter.</p>}</section></div>
        <aside><section className="panel panel-pad"><h2>Your points</h2><div className="points-line"><span><b>{mine.earned}</b>Earned</span><span><b>{mine.used}</b>Used</span><span><b>{mine.balance}</b>Left</span></div>{data.gifts.map((g: any) => <div key={g.id} className="row award-row"><Gift size={17} aria-hidden /><span>{g.label}<span className="small muted"> {g.cost} points</span></span><span className="spacer" /><button className="btn small" disabled={mine.balance < g.cost} onClick={() => act("gift", { gift: g.id, idempotency_key: newKey() }, "HR will hand it over.")}>Get it</button></div>)}
            {mine.gifts.map((g: any) => <p key={g.id} className="small muted" style={{ margin: "8px 0 0" }}>{g.label}: {g.given_at ? "handed over" : "on its way from HR"}</p>)}</section>
          <Nominate data={data} send={send} /></aside></div>
    </>
  );
}

function Most({ title, rows }: { title: string; rows: { name: string; count: number }[] }) {
  return <><h3>{title}</h3>{rows.map((r) => <div key={r.name} className="row small" style={{ margin: "6px 0 0" }}><span>{r.name}</span><span className="spacer" /><b>{r.count}</b></div>)}</>;
}

function Nominate({ data, send }: { data: any; send: (p: string, b: any, s: string) => Promise<string> }) {
  const empty = { person_id: "", award: "star", reason: "" };
  const [form, setForm] = useState(empty);
  const [error, setError] = useState("");
  const submit = async () => { const problem = await send("nominate", form, "Nomination sent to HR."); setError(problem); if (!problem) setForm(empty); };
  return (
    <section className="panel panel-pad stack time-fix"><h2>Nominate someone</h2>
      <label>Who<select value={form.person_id} onChange={(e) => setForm({ ...form, person_id: e.target.value })}><option value="">Choose a colleague</option>{data.people.map((p: any) => <option key={p.id} value={p.id}>{p.name}</option>)}</select></label>
      <label>For<select value={form.award} onChange={(e) => setForm({ ...form, award: e.target.value })}>{Object.entries(data.awards).map(([id, l]) => <option key={id} value={id}>{l as string}</option>)}</select></label>
      <label>What did they do?<textarea rows={3} maxLength={400} value={form.reason} onChange={(e) => setForm({ ...form, reason: e.target.value })} /></label>
      {error && <div className="refusal small">{error}</div>}<div><button className="btn primary" disabled={!form.person_id || !form.reason.trim()} onClick={submit}>Send nomination</button></div>
      {data.sent.map((s: any) => <p key={s.award + s.name} className="small muted" style={{ margin: 0 }}>You nominated {s.name} for {s.award}.</p>)}</section>
  );
}
