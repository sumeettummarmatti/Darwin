import { t as say } from "../languages";
import { useEffect, useState } from "react";
import { Eye, EyeOff, Printer } from "lucide-react";
import { api } from "../api";
import { useApp } from "../context";
import { usePoll } from "../hooks";
import PayExtras from "./PayExtras";
import TaxProofs from "./TaxProofs";

// Pay: your own payslips and tax choice, and (for HR operations and Finance) the month's pay run.
// No figure is worked out here: all of them come from the payroll rules on the server.
const inr = (v: number) => `${v < 0 ? "−" : ""}₹${Math.abs(Math.round(v || 0)).toLocaleString("en-IN")}`;
const monthName = (m: string) => new Date(`${m}-01T00:00:00`).toLocaleDateString("en-IN", { month: "long", year: "numeric" });

export default function Pay() {
  const [me, reload, error] = usePoll<any>("/api/payroll/mine", 8000);
  const [tab, setTab] = useState("slips");
  const [shown, setShown] = useState(false);
  if (error) return <div className="refusal">{error}</div>;
  if (!me) return <div className="empty">Loading your pay…</div>;
  const tabs = [["slips", "My payslips"], ["tax", "My tax"], ["extras", "Extras and loans"], ...(me.sees_run ? [["run", "Pay run"]] : [])];
  return (
    <>
      <div className="page-head"><h1>{say("Pay")}</h1><p>Every figure is worked out by {me.policy}, never by AI. Demo figures, not tax advice.</p></div>
      <div className="row no-print"><div className="tabs" role="tablist" style={{ flex: 1 }}>{tabs.map(([id, label]) => <button key={id} role="tab" aria-selected={tab === id} className={tab === id ? "active" : ""} onClick={() => setTab(id)}>{label}</button>)}</div>
        <button className="btn small" onClick={() => setShown(!shown)}>{shown ? <EyeOff size={15} /> : <Eye size={15} />} {shown ? "Hide amounts" : "Show amounts"}</button></div>
      <div className={shown ? "" : "pay-hidden"}>
        {tab === "slips" && <Slips me={me} />}
        {tab === "tax" && <Tax me={me} reload={reload} />}
        {tab === "extras" && <PayExtras />}
        {tab === "run" && <Run />}
      </div>
    </>
  );
}

function Slips({ me }: { me: any }) {
  const [at, setAt] = useState(0);
  const s = me.slips[at];
  if (!s) return <div className="empty">No payslip yet. It appears here when Finance signs off the month.</div>;
  const plus = [["Basic", s.basic], ["House rent allowance", s.house_rent], ["Other allowance", s.allowance], ["Expenses paid back", s.expenses], ["Bonus", s.bonus], ["Arrears", s.arrears], ["Salary loan paid to you", s.loan_paid_out]];
  const minus = [[s.days_before_joining ? "Unpaid days and days before you joined" : `Unpaid days (${s.unpaid_days})`, s.unpaid], ["Provident Fund", s.pf], ["Professional tax", s.professional_tax], ["Income tax", s.income_tax], ["Advance taken back", s.recover], ["Loan paid back", s.loan_due]];
  const list = (rows: any[]) => rows.filter(([, v]) => v > 0).map(([l, v]) => <div key={l} className="row"><span>{l}</span><span className="spacer" /><span className="amt">{inr(v)}</span></div>);
  return (
    <section className="panel panel-pad payslip">
      <div className="row"><div><h2 style={{ margin: 0 }}>{monthName(s.month)}</h2><div className="small muted">{s.name}, {s.person_id}. {s.id}</div></div><span className="spacer" />
        <span className="row no-print">{me.slips.length > 1 && <select value={at} onChange={(e) => setAt(+e.target.value)} aria-label="Month">{me.slips.map((x: any, i: number) => <option key={x.id} value={i}>{monthName(x.month)}</option>)}</select>}
          <button className="btn small" onClick={() => window.print()}><Printer size={15} /> Print</button></span></div>
      <div className="payslip-sides"><div className="stack" style={{ gap: 6 }}><b>You earned</b>{list(plus)}</div><div className="stack" style={{ gap: 6 }}><b>Taken off</b>{list(minus)}</div></div>
      <div className="row payslip-net"><span>Take-home pay</span><span className="spacer" /><b className="amt">{inr(s.net)}</b></div>
    </section>
  );
}

function Tax({ me, reload }: { me: any; reload: () => void }) {
  const { toast, go } = useApp();
  const [form, setForm] = useState<any>(me.declared);
  const [error, setError] = useState("");
  if (!me.taxed) return <div className="stack"><div className="empty">Your office is outside India, so Indian income tax and Provident Fund do not apply to you.</div>{me.sees_run && <TaxProofs go={go} />}</div>;
  const save = async () => { try { await api.post("/api/payroll/declaration", form); setError(""); reload(); toast("Saved. It counts from the next pay run."); } catch (e: any) { setError(e.message); } };
  const field = (f: string, label: string) => <label>{label}<input inputMode="numeric" value={form[f]} onChange={(e) => setForm({ ...form, [f]: e.target.value })} /><span className="small muted">Counts up to {inr(me.caps[f])}</span></label>;
  const [a, b] = [me.compare.new?.tax_year, me.compare.old?.tax_year];
  return (
    <div className="split main-first">
      <section className="panel panel-pad stack time-fix"><h2 style={{ margin: 0 }}>What you declare</h2>
        {Object.entries(me.regimes).map(([id, l]) => <label key={id} className="pay-choice"><input type="radio" name="regime" checked={form.regime === id} onChange={() => setForm({ ...form, regime: id })} />{l as string}</label>)}
        {form.regime === "old" && <>{field("savings", "Savings and investments a year")}{field("health", "Health insurance a year")}{field("rent", "Rent relief a year")}</>}
        {error && <div className="refusal small">{error}</div>}<div><button className="btn primary" onClick={save}>Save my choice</button></div></section>
      <section className="panel panel-pad stack"><h2 style={{ margin: 0 }}>Side by side, for a year</h2>
        {Object.entries(me.regimes).map(([id, l]) => <div key={id} className="row"><div>{l as string}<div className="small muted">taxed on <span className="amt">{inr(me.compare[id]?.taxable)}</span></div></div><span className="spacer" /><b className="amt">{inr(me.compare[id]?.tax_year)}</b></div>)}
        <p className="small muted" style={{ margin: 0 }}>{a === b ? "Both come to the same tax on what you have saved here." : `On what you have saved here, the ${a < b ? "new" : "old"} rules come to less tax.`} This is arithmetic from the rules, not advice.</p></section>
      <TaxProofs go={go} />
    </div>
  );
}

function Run() {
  const { toast, go } = useApp();
  const [month, setMonth] = useState("");
  const [d, setD] = useState<any>(null);
  const [error, setError] = useState("");
  const [answer, setAnswer] = useState("");
  const load = () => api.get<any>(`/api/payroll/run${month ? `?month=${month}` : ""}`).then(setD).catch((e: any) => setError(e.message));
  useEffect(() => { load(); }, [month]);
  if (!d) return error ? <div className="refusal">{error}</div> : <div className="empty">Working out the month…</div>;
  const step = { draft: 0, waiting: 1, signed: 2 }[d.state as string] ?? 0;
  const prepare = async () => { try { setD(await api.post("/api/payroll/run", { month: d.month })); setError(""); toast("Sent to Finance to sign off."); } catch (e: any) { setError(e.message); } };
  const askAi = async () => { const a = await api.post<any>(`/api/payroll/run/${d.month}/ask-ai-to-sign`); setAnswer(a.refused ? "Refused. Only the Finance Controller signs off pay, and the attempt is in the history log." : "Not refused. Open the history log."); };
  const t = d.totals, months = [...new Set([d.month, ...d.history.map((h: any) => h.month)])].sort().reverse() as string[];
  return (
    <div className="stack" style={{ gap: 16 }}>
      <section className="panel panel-pad stack">
        <div className="row"><h2 style={{ margin: 0 }}>{monthName(d.month)}</h2>{months.length > 1 && <select value={d.month} onChange={(e) => { setMonth(e.target.value); setAnswer(""); }} aria-label="Month">{months.map((m) => <option key={m} value={m}>{monthName(m)}</option>)}</select>}<span className="spacer" />
          {d.state === "draft" && d.may_prepare && <button className="btn primary" disabled={!!d.blocked.length} onClick={prepare}>Send to Finance</button>}
          {d.state === "waiting" && <><button className="btn small ghost" onClick={askAi}>Ask the AI to sign it off</button><button className="btn small" onClick={() => go("inbox")}>Open Approvals</button></>}</div>
        <ol className="pay-steps">{["Worked out", "With Finance", "Signed, payslips out"].map((l, i) => <li key={l} className={i < step ? "done" : i === step ? "now" : ""}>{l}</li>)}</ol>
        <div className="row small pay-sums"><span>Pay <b className="amt">{inr(t.gross)}</b></span><span>Unpaid days <b className="amt">{inr(-t.unpaid)}</b></span><span>PF and tax <b className="amt">{inr(-(t.pf + t.professional_tax + t.income_tax))}</b></span><span>Expenses <b className="amt">{inr(t.expenses)}</b></span><span>To pay out <b className="amt">{inr(t.net)}</b></span></div>
        {d.fingerprint && <p className="small muted" style={{ margin: 0 }}>{d.pay_run_id}, fingerprint {d.fingerprint}. {d.unchanged ? "Nothing has changed since it was prepared." : "The lines no longer match their fingerprint. Do not pay this run."}</p>}
        <p className="small muted" style={{ margin: 0 }}>No bank is connected, so signing this off sends no money.</p>
        {answer && <div className="refusal small">{answer}</div>}{error && <div className="refusal small">{error}</div>}
        {!!d.blocked.length && <div className="refusal small"><b>Fix these before the run can go:</b>{d.blocked.map((b: any) => <div key={b.person_id}>{b.name}: {b.why}</div>)}</div>}
      </section>
      <section className="panel" style={{ overflowX: "auto" }}><table className="t"><thead><tr><th>Person</th><th className="num">Pay</th><th className="num">Unpaid days</th><th className="num">PF</th><th className="num">Tax</th><th className="num">Expenses</th><th className="num">Take-home</th><th /></tr></thead>
        <tbody>{d.lines.map((l: any) => <tr key={l.person_id}><td>{l.name}<div className="small muted">{l.person_id}</div></td><td className="num amt">{inr(l.gross)}</td><td className="num">{l.unpaid_days || ""}</td><td className="num amt">{inr(l.pf)}</td><td className="num amt">{inr(l.professional_tax + l.income_tax)}</td><td className="num amt">{l.expenses ? inr(l.expenses) : ""}</td><td className="num amt"><b>{inr(l.net)}</b></td><td>{l.look_again && <span className="tag rule">Changed by over a quarter</span>}</td></tr>)}</tbody></table></section>
    </div>
  );
}
