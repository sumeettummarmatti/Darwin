import { useState } from "react";
import { api } from "../api";
import { usePoll } from "../hooks";

// Extras and loans: ask for a salary loan, see bonuses and arrears, and, for HR, ask for them. Two people approve each one.
const newKey = () => `px-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
const inr = (n: number) => `₹${Math.round(n).toLocaleString("en-IN")}`;
const monthName = (m: string) => new Date(`${m}-01T00:00:00`).toLocaleDateString("en-IN", { month: "long", year: "numeric" });
const STATE: Record<string, [string, string]> = { waiting: ["Waiting for approval", "warn"], approved: ["Approved", "ok"], turned_down: ["Turned down", "seal"] };

export default function PayExtras() {
  const [data, reload, error] = usePoll<any>("/api/payroll/extras", 8000);
  if (error) return <div className="refusal">{error}</div>;
  if (!data) return <div className="empty">Loading extras…</div>;
  const send = async (body: any) => { try { await api.post("/api/payroll/extras", body); reload(); return ""; } catch (e: any) { return e.message as string; } };
  const list = (title: string, rows: any[], names: boolean) => rows.length > 0 && <section className="panel panel-pad"><h2 style={{ margin: 0, fontSize: 18 }}>{title}</h2>{rows.map((r) => <div key={r.id} className="row award-row"><div><b>{names ? `${r.name}: ${r.label.toLowerCase()}` : r.label}</b> <span className="amt">{inr(r.amount)}</span> <span className="small muted">{r.id}, {monthName(r.month)}</span><div className="small">{r.reason}</div>
    {r.kind === "loan" && <div className="small muted">Paid back over {r.months} months, <span className="amt">{inr(r.monthly)}</span> a month{r.left !== null && <>. <span className="amt">{inr(r.left)}</span> left</>}</div>}
    {r.instalments?.length > 0 && <details className="small"><summary>See each month</summary><table className="t"><tbody>{r.instalments.map((i: any) => <tr key={i.month}><td>{monthName(i.month)}</td><td className="num amt">{inr(i.amount)}</td><td className="muted">{i.taken ? "Taken back" : "Planned"}</td></tr>)}</tbody></table></details>}</div><span className="spacer" /><span className={`tag ${STATE[r.state][1]}`}>{STATE[r.state][0]}</span></div>)}</section>;
  return <div className="stack" style={{ gap: 16, marginTop: 16 }}>
    <div className="hours-two"><Ask title="Ask for a salary loan" kinds={["loan"]} data={data} send={send} />{data.can_ask && <Ask title="Ask for a bonus or arrears" kinds={["bonus", "arrears"]} data={data} send={send} />}</div>
    {list("Yours", data.mine, false)}{list("Everyone else's", data.all, true)}</div>;
}

function Ask({ title, kinds, data, send }: { title: string; kinds: string[]; data: any; send: (b: any) => Promise<string> }) {
  const loan = kinds[0] === "loan";
  const empty = { kind: kinds[0], person_id: "", amount: "", months: "6", month: data.month, reason: "" };
  const [form, setForm] = useState(empty);
  const [key, setKey] = useState(newKey);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const submit = async () => { setBusy(true); const problem = await send({ ...form, person_id: loan ? undefined : form.person_id, idempotency_key: key }); setBusy(false); setError(problem); if (!problem) { setForm(empty); setKey(newKey()); } };
  const set = (part: any) => setForm({ ...form, ...part });
  return <section className="panel panel-pad stack time-fix"><div><h2>{title}</h2><p className="small muted" style={{ margin: "4px 0 0" }}>{loan ? "No interest. Up to two months of basic pay, taken back from your salary." : "Paid with that month's salary, and taxed in the same month."} The HR Head and Finance both approve.</p></div>
    {!loan && <div className="hours-dates"><label>Who<select value={form.person_id} onChange={(e) => set({ person_id: e.target.value })}><option value="">Choose a person</option>{data.people.map((p: any) => <option key={p.id} value={p.id}>{p.name}</option>)}</select></label>
      <label>What<select value={form.kind} onChange={(e) => set({ kind: e.target.value })}>{kinds.map((k) => <option key={k} value={k}>{data.kinds[k]}</option>)}</select></label></div>}
    <div className="hours-dates"><label>Amount in rupees<input type="number" min="1" value={form.amount} onChange={(e) => set({ amount: e.target.value })} /></label>
      {loan ? <label>Months to pay it back<input type="number" min="1" max="12" value={form.months} onChange={(e) => set({ months: e.target.value })} /></label> : <label>Month<input type="month" min={data.month} value={form.month} onChange={(e) => set({ month: e.target.value })} /></label>}</div>
    <label>Why<input maxLength={300} value={form.reason} onChange={(e) => set({ reason: e.target.value })} /></label>{error && <div className="refusal small">{error}</div>}
    <div><button className="btn primary" disabled={busy || !form.amount || !form.reason.trim() || (!loan && !form.person_id)} onClick={submit}>{loan ? "Ask for the loan" : "Send for approval"}</button></div></section>;
}
