import { useState } from "react";
import { api } from "../api";
import { useApp } from "../context";
import { usePoll } from "../hooks";

// Pay review: a manager proposes raises for their own team and sees the budget move as they type.
// The guideline, the budget and the final checks come from the server. No AI suggests anyone's pay.
const STATE: Record<string, [string, string]> = { waiting: ["With the HR Head, then Finance", "rule"], approved: ["Approved", "ok"], turned_down: ["Turned down", "seal"] };
const inr = (v: number) => `₹${Math.round(v).toLocaleString("en-IN")}`;
const day = (d: string) => new Date(`${d}T00:00:00`).toLocaleDateString("en-IN", { day: "numeric", month: "long", year: "numeric" });

export default function PayReview() {
  const [data, reload, error] = usePoll<any>("/api/pay-review", 8000);
  if (error) return <div className="refusal">{error}</div>;
  if (!data) return <div className="empty">Loading the pay review…</div>;
  return (
    <>
      <div className="page-head"><h1>{data.cycle.label}</h1><p>New pay starts on {day(data.cycle.from)}. The guideline comes from {data.policy}: the published rating and where someone sits in the range for their grade. People decide; AI is not used here.</p></div>
      {data.review ? <Sent r={data.review} mine /> : data.team.length ? <Propose data={data} reload={reload} /> : !data.everyone && <div className="empty">Nobody reports to you, so there is nothing to propose.</div>}
      {data.budgets && <Budgets data={data} reload={reload} />}
      {data.everyone?.map((r: any) => <Sent key={r.id} r={r} />)}
      {data.everyone && !data.everyone.length && !data.team.length && <div className="empty">No manager has sent a review yet.</div>}
    </>
  );
}

const at = (place: number) => `${Math.max(0, Math.min(100, (place - 0.6) * 125))}%`;

// Every manager's budget for the HR Head and Finance. The HR Head can move what is unspent; the total stays the same.
function Budgets({ data, reload }: { data: any; reload: () => void }) {
  const { toast } = useApp();
  const [form, setForm] = useState({ from_id: "", to_id: "", amount: "" });
  const [key, setKey] = useState(() => crypto.randomUUID());
  const [error, setError] = useState("");
  const sum = (f: string) => data.budgets.reduce((n: number, b: any) => n + b[f], 0);
  async function move() { try { await api.post("/api/pay-review/move-budget", { ...form, idempotency_key: key }); setKey(crypto.randomUUID()); setForm({ from_id: "", to_id: "", amount: "" }); setError(""); reload(); toast("Moved."); } catch (e: any) { setError(e.message); } }
  const choose = (f: "from_id" | "to_id", label: string) => <label>{label}<select value={form[f]} onChange={(e) => setForm({ ...form, [f]: e.target.value })}><option value="">Choose</option>{data.budgets.map((b: any) => <option key={b.manager_id} value={b.manager_id}>{b.manager}, {inr(b.left)} left</option>)}</select></label>;
  return <section className="panel panel-pad stack time-fix" style={{ margin: "16px 0" }}><div className="row"><h2 style={{ margin: 0 }}>Budgets</h2><span className="spacer" /><span className="small muted">{inr(sum("used"))} used of {inr(sum("budget"))} a month</span></div>
    {data.can_move && <div className="row dash-form">{choose("from_id", "Take from")}{choose("to_id", "Give to")}<label>Amount a month, ₹<input inputMode="numeric" value={form.amount} onChange={(e) => setForm({ ...form, amount: e.target.value })} /></label><button className="btn primary" disabled={!form.from_id || !form.to_id || !form.amount} onClick={move}>Move budget</button></div>}
    {error && <div className="refusal small">{error}</div>}
    <div style={{ maxHeight: 320, overflow: "auto" }}><table className="t"><thead><tr><th>Manager</th><th className="num">Budget</th><th className="num">Moved</th><th className="num">Used</th><th className="num">Left</th></tr></thead><tbody>{data.budgets.map((b: any) => <tr key={b.manager_id}><td>{b.manager}</td><td className="num">{inr(b.budget)}</td><td className="num">{b.moved ? `${b.moved > 0 ? "+" : "−"}${inr(Math.abs(b.moved))}` : ""}</td><td className="num">{inr(b.used)}</td><td className="num"><b>{inr(b.left)}</b></td></tr>)}</tbody></table></div></section>;
}

function Propose({ data, reload }: { data: any; reload: () => void }) {
  const { toast } = useApp();
  const [form, setForm] = useState<Record<string, { raise_pct: string; reason: string }>>({});
  const [error, setError] = useState("");
  const set = (id: string, f: string, v: string) => setForm({ ...form, [id]: { ...{ raise_pct: "", reason: "" }, ...form[id], [f]: v } });
  const used = data.team.reduce((s: number, t: any) => s + (t.basic * (+(form[t.person_id]?.raise_pct || 0) || 0)) / 100, 0);
  const left = data.budget - used;
  const raises = Object.entries(form).filter(([, v]) => v.raise_pct !== "").map(([person_id, v]) => ({ person_id, ...v }));
  async function send() { try { await api.post("/api/pay-review", { raises }); setError(""); reload(); toast("Sent to the HR Head."); } catch (e: any) { setError(e.message); } }
  return (
    <section className="panel">
      <div className="panel-pad review-budget"><div className="row"><span><b>{inr(Math.abs(left))}</b> {left < 0 ? "over your budget" : "left"} of {inr(data.budget)} a month</span><span className="spacer" /><button className="btn primary" disabled={!raises.length || left < 0} onClick={send}>Send to the HR Head</button></div>
        <div className="leave-bar"><i style={{ width: `${Math.min(100, (100 * used) / Math.max(data.budget, 1))}%`, background: left < 0 ? "var(--seal)" : undefined }} /></div>
        <p className="small muted" style={{ margin: "8px 0 0" }}>Place in range is pay against the middle of the range for the grade, where 100% is the middle. The small marks are others in your team on the same grade.</p>
        {error && <div className="refusal small" style={{ marginTop: 10 }}>{error}</div>}</div>
      <div style={{ overflowX: "auto" }}><table className="t time-fix"><thead><tr><th>Person</th><th>Rating</th><th className="num">Basic a month</th><th>Place in range</th><th>Guideline</th><th>Raise, %</th><th>Reason, if outside</th></tr></thead>
        <tbody>{data.team.map((t: any) => {
          const pct = +(form[t.person_id]?.raise_pct || 0), outside = form[t.person_id]?.raise_pct && (pct < t.low || pct > t.high);
          return <tr key={t.person_id}><td>{t.name}<div className="small muted">{t.grade}</div></td><td>{t.rating === "none" ? <span className="muted">Not yet</span> : t.rating}</td><td className="num">{inr(t.basic)}{pct > 0 && <div className="small muted">{inr(t.basic * (1 + pct / 100))}</div>}</td>
            <td><div className="range" title={`${Math.round(t.place * 100)}% of the middle of the range`}>{data.team.map((o: any) => o.person_id !== t.person_id && o.grade === t.grade && <u key={o.person_id} style={{ left: at(o.place) }} />)}<i style={{ left: at(t.place * (1 + pct / 100)) }} /></div><div className="small muted">{Math.round(t.place * 100)}%{pct > 0 && ` to ${Math.round(t.place * (1 + pct / 100) * 100)}%`}</div></td><td>{t.low} to {t.high}%</td>
            {t.eligible ? <><td><input aria-label={`Raise for ${t.name}`} style={{ width: 70 }} inputMode="decimal" value={form[t.person_id]?.raise_pct || ""} onChange={(e) => set(t.person_id, "raise_pct", e.target.value)} /></td>
              <td><input aria-label={`Reason for ${t.name}`} value={form[t.person_id]?.reason || ""} placeholder={outside ? "Needed: say why" : ""} onChange={(e) => set(t.person_id, "reason", e.target.value)} /></td></> : <td colSpan={2} className="small muted">Joins the review after six months here</td>}</tr>;
        })}</tbody></table></div>
    </section>
  );
}

function Sent({ r, mine }: { r: any; mine?: boolean }) {
  const [answer, setAnswer] = useState("");
  const askAi = async () => { const a = await api.post<any>("/api/pay-review/ask-ai-to-approve"); setAnswer(a.refused ? "Refused. Only the HR Head and Finance approve pay, and the attempt is in the history log." : "Not refused. Open the history log."); };
  return (
    <section className="panel claim"><div className="panel-pad row"><div><b>{mine ? "Your review" : `${r.manager}'s review`}</b><div className="small muted">{inr(r.total_raise)} a month more, on {inr(r.total_pay)}</div></div><span className="spacer" />
      {mine && r.state === "waiting" && <button className="btn small ghost" onClick={askAi}>Ask the AI to approve it</button>}<span className={`tag ${STATE[r.state][1]}`}>{STATE[r.state][0]}</span></div>
      {answer && <div className="refusal small">{answer}</div>}
      <table className="t"><tbody>{r.lines.map((l: any) => <tr key={l.person_id}><td>{l.name}</td><td className="num">{inr(l.basic)}</td><td className="num">+{l.raise_pct}%</td><td className="num"><b>{inr(l.new_basic)}</b></td><td className="small">{l.outside && <span className="tag rule">Outside the guideline</span>} {l.reason}</td></tr>)}</tbody></table></section>
  );
}
