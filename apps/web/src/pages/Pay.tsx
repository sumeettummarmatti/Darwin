import { t as say } from "../languages";
import { useEffect, useState } from "react";
import { Eye, EyeOff, Printer } from "lucide-react";
import { fmtTime, api } from "../api";
import { useApp } from "../context";
import { downloadRows } from "../decisionSheet";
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
  const tabs = [["slips", "My payslips"], ["package", "My pay package"], ["sheet", "Month by month"], ["tax", "My tax"], ["extras", "Extras and loans"], ...(me.sees_run ? [["run", "Pay run"]] : [])];
  return (
    <>
      <div className="page-head"><h1>{say("Pay")}</h1><p>Every figure is worked out by {me.policy}, never by AI. Demo figures, not tax advice.</p></div>
      <div className="row no-print"><div className="tabs" role="tablist" style={{ flex: 1 }}>{tabs.map(([id, label]) => <button key={id} role="tab" aria-selected={tab === id} className={tab === id ? "active" : ""} onClick={() => setTab(id)}>{label}</button>)}</div>
        <button className="btn small" onClick={() => setShown(!shown)}>{shown ? <EyeOff size={15} /> : <Eye size={15} />} {shown ? "Hide amounts" : "Show amounts"}</button></div>
      <div className={shown ? "" : "pay-hidden"}>
        {tab === "slips" && <Slips me={me} />}
        {tab === "package" && <Package me={me} />}
        {tab === "sheet" && <Sheet me={me} />}
        {tab === "tax" && <Tax me={me} reload={reload} />}
        {tab === "extras" && <PayExtras />}
        {tab === "run" && <Run />}
      </div>
    </>
  );
}

const day = (d: string) => new Date(`${d}T00:00:00`).toLocaleDateString("en-IN", { day: "numeric", month: "long", year: "numeric" });

// Every change to your pay, and the parts of the one you pick, by the month and by the year.
function Package({ me }: { me: any }) {
  const [from, setFrom] = useState<string>(me.package.find((p: any) => p.state === "now")?.from);
  const p = me.package.find((x: any) => x.from === from) || me.package[0];
  if (!p) return <div className="empty">There is no salary on your record yet. Ask HR to add it.</div>;
  const parts = [["Basic", p.basic], ["House rent allowance", p.house_rent], ["Other allowance", p.allowance]];
  return (
    <div className="stack" style={{ gap: 16 }}>
      <section className="panel"><table className="t"><thead><tr><th>From</th><th className="num">A month</th><th className="num">A year</th><th /></tr></thead>
        <tbody>{me.package.map((x: any) => <tr key={x.from}><td>{day(x.from)} {x.state !== "before" && <span className={`tag ${x.state === "now" ? "ok" : "rule"}`}>{x.state === "now" ? "Now" : "Starts later"}</span>}</td><td className="num amt">{inr(x.gross)}</td><td className="num amt">{inr(x.gross * 12)}</td><td className="num"><button className="btn small" aria-pressed={x.from === p.from} onClick={() => setFrom(x.from)}>See parts</button></td></tr>)}</tbody></table></section>
      <section className="panel panel-pad"><h2 style={{ margin: "0 0 8px" }}>From {day(p.from)}</h2>
        <table className="t"><thead><tr><th>Part</th><th className="num">A month</th><th className="num">A year</th></tr></thead>
          <tbody>{parts.map(([l, v]) => <tr key={l}><td>{l}</td><td className="num amt">{inr(v as number)}</td><td className="num amt">{inr((v as number) * 12)}</td></tr>)}<tr><td><b>Total</b></td><td className="num amt"><b>{inr(p.gross)}</b></td><td className="num amt"><b>{inr(p.gross * 12)}</b></td></tr></tbody></table>
        <p className="small muted" style={{ margin: "10px 0 0" }}>Before Provident Fund and tax.</p></section>
    </div>
  );
}

// The signed payslips side by side. Nothing is added up here that is not on a payslip.
const SHEET = [["Basic", "basic"], ["House rent allowance", "house_rent"], ["Other allowance", "allowance"], ["Bonus", "bonus"], ["Arrears", "arrears"], ["Expenses paid back", "expenses"], ["Salary loan paid to you", "loan_paid_out"], ["Unpaid days", "unpaid"], ["Provident Fund", "pf"], ["Professional tax", "professional_tax"], ["Income tax", "income_tax"], ["Advance taken back", "recover"], ["Loan paid back", "loan_due"], ["Take-home pay", "net"]];
const TAKEN = ["unpaid", "pf", "professional_tax", "income_tax", "recover", "loan_due"];
function Sheet({ me }: { me: any }) {
  const months = [...me.slips].sort((a: any, b: any) => a.month.localeCompare(b.month));
  if (!months.length) return <div className="empty">Nothing to show yet. Each month appears here when Finance signs it off.</div>;
  const value = (s: any, f: string) => (TAKEN.includes(f) ? -1 : 1) * (s[f] || 0);
  const rows = SHEET.filter(([, f]) => months.some((s: any) => s[f]));
  const download = () => downloadRows("my-pay.csv", [["", ...months.map((s: any) => monthName(s.month))], ...rows.map(([l, f]) => [l, ...months.map((s: any) => value(s, f))])]);
  return <section className="panel"><div className="panel-pad row"><h2 style={{ margin: 0 }}>Month by month</h2><span className="spacer" /><button className="btn small" onClick={download}>Download</button></div>
    <div style={{ overflowX: "auto" }}><table className="t"><thead><tr><th>Part</th>{months.map((s: any) => <th key={s.id} className="num">{monthName(s.month)}</th>)}</tr></thead>
      <tbody>{rows.map(([l, f]) => <tr key={f}><td>{f === "net" ? <b>{l}</b> : l}</td>{months.map((s: any) => <td key={s.id} className="num amt">{f === "net" ? <b>{inr(s.net)}</b> : inr(value(s, f))}</td>)}</tr>)}</tbody></table></div></section>;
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
    <><div className="split main-first">
      <section className="panel panel-pad stack time-fix"><h2 style={{ margin: 0 }}>What you declare</h2>
        {Object.entries(me.regimes).map(([id, l]) => <label key={id} className="pay-choice"><input type="radio" name="regime" checked={form.regime === id} onChange={() => setForm({ ...form, regime: id })} />{l as string}</label>)}
        {form.regime === "old" && <>{field("savings", "Savings and investments a year")}{field("health", "Health insurance a year")}{field("rent", "Rent relief a year")}</>}
        {error && <div className="refusal small">{error}</div>}<div><button className="btn primary" onClick={save}>Save my choice</button></div></section>
      <section className="panel panel-pad stack"><h2 style={{ margin: 0 }}>Side by side, for a year</h2>
        {Object.entries(me.regimes).map(([id, l]) => <div key={id} className="row"><div>{l as string}<div className="small muted">taxed on <span className="amt">{inr(me.compare[id]?.taxable)}</span></div></div><span className="spacer" /><b className="amt">{inr(me.compare[id]?.tax_year)}</b></div>)}
        <p className="small muted" style={{ margin: 0 }}>{a === b ? "Both come to the same tax on what you have saved here." : `On what you have saved here, the ${a < b ? "new" : "old"} rules come to less tax.`} This is arithmetic from the rules, not advice.</p></section>
      <TaxProofs go={go} />
    </div>
    <section className="panel panel-pad" style={{ marginTop: 16 }}><details><summary>See how it is worked out</summary><table className="t"><thead><tr><th>For a year</th>{Object.keys(me.regimes).map((id) => <th key={id} className="num">{id === "new" ? "New" : "Old"}</th>)}</tr></thead>
          <tbody>{[["Pay", "year_pay"], ["Standard deduction", "standard"], ["What you declared, up to the limits", "deductions"], ["Taxed on", "taxable"], ["No tax if this is at most", "no_tax_up_to"], [`Tax, with ${Math.round((me.compare.new?.cess || 0) * 100)}% cess`, "tax_year"]].map(([l, f]) => <tr key={f}><td>{l}</td>{Object.keys(me.regimes).map((id) => <td key={id} className="num amt">{inr((["standard", "deductions"].includes(f) ? -1 : 1) * (me.compare[id]?.[f] || 0))}</td>)}</tr>)}</tbody></table></details></section></>
  );
}

// Before the month goes to Finance: who is in it, what nobody has decided yet, and what changes pay.
function Checks({ c }: { c: any }) {
  const changes = c.changes.filter((x: any) => x.people);
  return <div className="pay-checks"><div><b>People</b><div>{c.people} to pay</div><div>{c.joined.length ? `Joined this month: ${c.joined.join(", ")}` : "Nobody joined this month"}</div><div>{c.look_again ? `${c.look_again} changed by over a quarter` : "No big changes in pay"}</div></div>
    <div><b>Still undecided</b>{c.waiting.length ? c.waiting.map((w: any) => <div key={w.label}>{w.label}: {w.count}</div>) : <div>Nothing is waiting</div>}{!!c.waiting.length && <div className="muted">What is not approved before you send is left out of this month.</div>}</div>
    <div><b>Changes to pay</b>{changes.length ? changes.map((x: any) => <div key={x.label}>{x.label}: <span className="amt">{inr(x.amount)}</span>, {x.people} {x.people === 1 ? "person" : "people"}</div>) : <div>None this month</div>}</div></div>;
}

// The checklist for the month: who looked at what. Finance sees it too, and what nobody has looked at.
function Checklist({ month, state }: { month: string; state: string }) {
  const [c, setC] = useState<any>(null);
  const [error, setError] = useState("");
  useEffect(() => { api.get<any>(`/api/payroll/run/${month}/checklist`).then(setC).catch((e: any) => setError(e.message)); }, [month, state]);
  const tick = async (item: string, done: boolean) => { try { setC(await api.post(`/api/payroll/run/${month}/checklist`, { item, done })); setError(""); } catch (e: any) { setError(e.message); } };
  if (!c) return error ? <div className="refusal small">{error}</div> : null;
  return <section className="panel panel-pad stack" style={{ gap: 8 }}><div className="row"><h2 style={{ margin: 0 }}>Checklist</h2><span className="spacer" /><span className="small muted">{c.left ? `${c.left} of ${c.items.length} not looked at yet` : "Everything has been looked at"}</span></div>
    {c.items.map((i: any) => <label key={i.id} className="row" style={{ gap: 10 }}><input type="checkbox" checked={!!i.by} disabled={!c.may_tick} onChange={(e) => tick(i.id, e.target.checked)} /><span>{i.text}</span><span className="spacer" />{i.by && <span className="small muted">{i.by}, {fmtTime(i.at)}</span>}</label>)}
    <p className="small muted" style={{ margin: 0 }}>A tick records who looked. It does not change pay, and the Finance Controller still signs.</p>{error && <div className="refusal small">{error}</div>}</section>;
}

// This month beside the last one Finance signed.
function Against({ a, month }: { a: any; month: string }) {
  const change = (then: number, now: number) => now === then ? "No change" : `${now > then ? "+" : "−"}${inr(Math.abs(now - then))}`;
  return <section className="panel"><div className="panel-pad"><h2 style={{ margin: 0 }}>Against {monthName(a.month)}</h2>
    <p className="small" style={{ margin: "6px 0 0" }}>{a.people[1]} people, {a.people[0]} last time.{a.added.length > 0 && ` New: ${a.added.join(", ")}.`}{a.gone.length > 0 && ` No longer paid: ${a.gone.join(", ")}.`}</p></div>
    <table className="t"><thead><tr><th>Total</th><th className="num">{monthName(a.month)}</th><th className="num">{monthName(month)}</th><th className="num">Change</th></tr></thead>
      <tbody>{a.rows.map((r: any) => <tr key={r.label}><td>{r.label}</td><td className="num amt">{inr(r.then)}</td><td className="num amt">{inr(r.now)}</td><td className="num amt">{change(r.then, r.now)}</td></tr>)}</tbody></table></section>;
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
        {d.state === "draft" && d.checks && <Checks c={d.checks} />}
        {answer && <div className="refusal small">{answer}</div>}{error && <div className="refusal small">{error}</div>}
        {!!d.blocked.length && <div className="refusal small"><b>Fix these before the run can go:</b>{d.blocked.map((b: any) => <div key={b.person_id}>{b.name}: {b.why}</div>)}</div>}
      </section>
      <Checklist month={d.month} state={d.state} />
      {d.against && <Against a={d.against} month={d.month} />}
      <div className="row"><h2 style={{ margin: 0 }}>Everyone's pay</h2><span className="spacer" /><button className="btn small" onClick={() => downloadRows(`pay-${d.month}.csv`, [["Person", "Number", ...SHEET.map(([l]) => l)], ...d.lines.map((l: any) => [l.name, l.person_id, ...SHEET.map(([, f]) => (TAKEN.includes(f) ? -1 : 1) * (l[f] || 0))])])}>Download the list</button></div>
      <section className="panel" style={{ overflowX: "auto" }}><table className="t"><thead><tr><th>Person</th><th className="num">Pay</th><th className="num">Unpaid days</th><th className="num">PF</th><th className="num">Tax</th><th className="num">Expenses</th><th className="num">Take-home</th><th /></tr></thead>
        <tbody>{d.lines.map((l: any) => <tr key={l.person_id}><td>{l.name}<div className="small muted">{l.person_id}</div></td><td className="num amt">{inr(l.gross)}</td><td className="num">{l.unpaid_days || ""}</td><td className="num amt">{inr(l.pf)}</td><td className="num amt">{inr(l.professional_tax + l.income_tax)}</td><td className="num amt">{l.expenses ? inr(l.expenses) : ""}</td><td className="num amt"><b>{inr(l.net)}</b></td><td>{l.look_again && <span className="tag rule">Changed by over a quarter</span>}</td></tr>)}</tbody></table></section>
    </div>
  );
}
