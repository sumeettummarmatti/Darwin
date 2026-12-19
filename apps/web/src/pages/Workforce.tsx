import { t as say } from "../languages";
import { useState } from "react";
import { Bot, Send } from "lucide-react";
import { api, fmtInr, fmtTime } from "../api";
import { useApp } from "../context";
import { usePoll } from "../hooks";

// Workforce plan: planned vs actual vs open requisitions per department, the gap (counting people who are
// leaving) and what it would cost to fill, and a form to ask for headcount. Approving headcount is a
// person's decision: the department head, then finance.

const input = { border: "1px solid var(--line)", borderRadius: "var(--r-sm)", padding: "6px 8px", background: "var(--surface)" };
const STATE_TONE: Record<string, string> = { approved: "ok", waiting: "rule", turned_down: "seal", stopped: "", in_progress: "agent" };
const newKey = () => `wf-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;

export default function Workforce() {
  const { user } = useApp();
  const [quarter, setQuarter] = useState<string | null>(null);
  const [plan, reloadPlan, error] = usePoll<any>(`/api/workforce${quarter ? `?quarter=${quarter}` : ""}`, 5000);
  const [requests, reloadRequests] = usePoll<any[]>("/api/workforce/requests", 5000);
  const reload = () => { reloadPlan(); reloadRequests(); };

  if (error) return <div className="refusal">{error}</div>;
  if (!plan) return <div className="empty">Loading the plan…</div>;
  const t = plan.totals;
  return (
    <>
      <div className="page-head">
        <h1>{say("Workforce plan")}</h1>
        <p>The approved plan against the people here today. The gap counts people who are on their way out and the posts already approved. Plan and cost figures come from {plan.policy}.</p>
      </div>

      <div className="row" style={{ gap: 6, marginBottom: 12 }}>
        {plan.quarters.map((q: string) => (
          <button key={q} className={`btn small ${plan.quarter === q ? "primary" : ""}`} onClick={() => setQuarter(q)}>{q}</button>
        ))}
      </div>

      <div className="grid g3" style={{ marginBottom: 16 }}>
        <Figure n={`${t.actual} / ${t.planned}`} l="people here today / planned" />
        <Figure n={t.gap_to_fill} l={`still to hire (${t.pending_exits} leaving, ${t.open_requisitions} approved posts)`} />
        <Figure n={fmtInr(t.gap_cost_inr_per_year, 0)} l="yearly cost of filling the gap" />
      </div>

      <div className="split main-first">
        <section className="panel">
          <div className="panel-pad"><h2 style={{ margin: 0 }}>By department, {plan.quarter}</h2></div>
          <table className="t">
            <thead><tr><th>Department</th><th>Planned</th><th>Here today</th><th>Leaving</th><th>Approved posts</th><th>Waiting approval</th><th>Gap</th><th>Cost of the gap a year</th></tr></thead>
            <tbody>
              {plan.rows.map((r: any) => (
                <tr key={r.department}>
                  <td><b>{r.department_name}</b></td><td>{r.planned}</td><td>{r.actual}</td><td>{r.pending_exits}</td>
                  <td>{r.open_requisitions}</td><td>{r.pending_requests}</td>
                  <td>{r.gap > 0 ? <b>{r.gap} to hire</b> : r.gap < 0 ? <span className="muted">{-r.gap} over plan</span> : "On plan"}</td>
                  <td>{fmtInr(r.gap_cost_inr_per_year, 0)}<div className="small muted">costed at {r.costed_at_grade}</div></td>
                </tr>
              ))}
              {!plan.rows.length && <tr><td colSpan={8} className="empty">No departments in your view have a plan.</td></tr>}
            </tbody>
          </table>
          <GapChart rows={plan.rows} />
        </section>

        <div className="stack" style={{ gap: 16 }}>
          {plan.may_request ? <RequestForm plan={plan} onSent={reload} /> : (
            <section className="panel panel-pad small muted">Department heads and HR ask for headcount. You can see the plan and approve requests that are waiting for you.</section>
          )}
          <section className="panel panel-pad stack" style={{ gap: 6 }}>
            <h2 style={{ margin: 0 }}>Cost per person a year</h2>
            {plan.bands.map((b: any) => (
              <div key={b.band} className="row small"><span>{b.label}</span><span className="spacer" /><b>{fmtInr(b.cost_inr_per_year, 0)}</b></div>
            ))}
          </section>
        </div>
      </div>

      <Requests requests={requests || []} user={user} onChange={reload} />
    </>
  );
}

function Figure({ n, l }: { n: any; l: string }) {
  return <section className="panel panel-pad"><div className="figure"><span className="n">{n}</span><span className="l">{l}</span></div></section>;
}

// Plan vs the people who will still be here, with approved posts stacked on top. The gap is what is left.
function GapChart({ rows }: { rows: any[] }) {
  const max = Math.max(1, ...rows.map((r) => Math.max(r.planned, r.actual + r.open_requisitions)));
  return (
    <div className="panel-pad stack" style={{ gap: 10 }}>
      <div className="row small muted" style={{ gap: 14, flexWrap: "wrap" }}>
        <Key c="var(--ink-2)" l="Staying" /><Key c="var(--warn)" l="Leaving" /><Key c="var(--ok)" l="Approved posts" /><Key c="var(--seal-soft)" l="Gap to plan" border />
      </div>
      {rows.map((r) => {
        const staying = r.actual - r.pending_exits;
        const pct = (n: number) => `${(100 * Math.max(0, n)) / max}%`;
        return (
          <div key={r.department} className="stack" style={{ gap: 3 }}>
            <div className="row small"><span>{r.department_name}</span><span className="spacer" /><span className="muted">plan {r.planned}</span></div>
            <div className="bar" style={{ height: 14, position: "relative" }}>
              <span style={{ width: pct(staying), background: "var(--ink-2)" }} />
              <span style={{ width: pct(r.pending_exits), background: "var(--warn)" }} />
              <span style={{ width: pct(r.open_requisitions), background: "var(--ok)" }} />
              <span style={{ width: pct(r.gap_to_fill), background: "var(--seal-soft)", outline: "1px dashed var(--seal)" }} />
              <i style={{ position: "absolute", left: pct(r.planned), top: -2, bottom: -2, borderLeft: "2px solid var(--ink)" }} />
            </div>
          </div>
        );
      })}
    </div>
  );
}

function Key({ c, l, border }: { c: string; l: string; border?: boolean }) {
  return <span className="row" style={{ gap: 4 }}><i style={{ width: 10, height: 10, background: c, display: "inline-block", outline: border ? "1px dashed var(--seal)" : undefined }} />{l}</span>;
}

function RequestForm({ plan, onSent }: { plan: any; onSent: () => void }) {
  const [form, setForm] = useState<any>({ department: plan.rows[0]?.department || "", grade: "L4", headcount: 1, quarter: plan.quarter, reason: "" });
  const [key, setKey] = useState(newKey());
  const [err, setErr] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const set = (k: string, v: any) => setForm({ ...form, [k]: v });
  const band = plan.bands.find((b: any) => b.grades.includes(form.grade));
  async function send() {
    setBusy(true); setErr(null);
    try {
      const r = await api.post("/api/workforce/requests", { ...form, headcount: Number(form.headcount), idempotency_key: key });
      setDone(`Sent. ${r.state_label}.`); setKey(newKey()); onSent();
    } catch (e: any) { setErr(e.message); } finally { setBusy(false); }
  }
  return (
    <section className="panel panel-pad stack" style={{ gap: 8 }}>
      <h2 style={{ margin: 0 }}>Request headcount</h2>
      <label className="stack small" style={{ gap: 3 }}>Department
        <select style={input} value={form.department} onChange={(e) => set("department", e.target.value)}>
          {plan.rows.map((r: any) => <option key={r.department} value={r.department}>{r.department_name}</option>)}
        </select>
      </label>
      <div className="row" style={{ gap: 8 }}>
        <label className="stack small" style={{ gap: 3 }}>Quarter
          <select style={input} value={form.quarter} onChange={(e) => set("quarter", e.target.value)}>
            {plan.quarters.map((q: string) => <option key={q}>{q}</option>)}
          </select>
        </label>
        <label className="stack small" style={{ gap: 3 }}>Grade
          <select style={input} value={form.grade} onChange={(e) => set("grade", e.target.value)}>
            {plan.grades.map((g: string) => <option key={g}>{g}</option>)}
          </select>
        </label>
        <label className="stack small" style={{ gap: 3 }}>People
          <input style={{ ...input, width: 70 }} type="number" min={plan.limits.min} max={plan.limits.max} value={form.headcount} onChange={(e) => set("headcount", e.target.value)} />
        </label>
      </div>
      <label className="stack small" style={{ gap: 3 }}>Why
        <input style={input} value={form.reason} placeholder="What the people will work on" onChange={(e) => set("reason", e.target.value)} />
      </label>
      {band && <span className="small muted">About {fmtInr(band.cost_inr_per_year * Number(form.headcount || 0), 0)} a year ({band.label}). Goes to the department head, then finance.</span>}
      <div><button className="btn primary" disabled={busy || !form.department} onClick={send}><Send size={14} /> Send request</button></div>
      {err && <div className="refusal small">{err}</div>}
      {done && <div className="notice small">{done}</div>}
    </section>
  );
}

function Requests({ requests, user, onChange }: { requests: any[]; user: any; onChange: () => void }) {
  const [msg, setMsg] = useState<Record<string, string>>({});
  async function decide(r: any, decision: string) {
    try { await api.post(`/api/workforce/requests/${r.id}/decide`, { decision, context_hash: r.task.context_hash }); onChange(); }
    catch (e: any) { setMsg({ ...msg, [r.id]: e.message }); }
  }
  async function askAi(r: any) {
    const out = await api.post(`/api/workforce/requests/${r.id}/ask-ai-to-approve`);
    setMsg({ ...msg, [r.id]: out.refused ? "Refused. Only a person can approve headcount. The platform stopped the AI and logged the attempt." : "Not refused?" });
  }
  return (
    <section className="panel" style={{ marginTop: 16 }}>
      <div className="panel-pad"><h2 style={{ margin: 0 }}>Headcount requests</h2></div>
      <table className="t">
        <thead><tr><th>Request</th><th>Cost a year</th><th>Where it is</th><th></th></tr></thead>
        <tbody>
          {requests.map((r) => {
            const mine = r.task && user.roles.includes(r.task.next_role);
            return (
              <tr key={r.id}>
                <td><b>{r.headcount} × {r.grade} in {r.department_name}</b>, {r.quarter}
                  <div className="small muted">{r.reason} · asked by {r.requested_by}, {fmtTime(r.requested_at)}</div></td>
                <td>{fmtInr(r.cost_inr_per_year, 0)}</td>
                <td><span className={`tag ${STATE_TONE[r.state] || ""}`}>{r.state_label}</span>
                  {r.approvals.length > 0 && <div className="small muted">Approved so far by {r.approvals.map((a: any) => a.name).join(", ")}</div>}
                  {msg[r.id] && <div className="small" style={{ color: "var(--seal)" }}>{msg[r.id]}</div>}</td>
                <td className="row" style={{ gap: 6 }}>
                  {mine && <><button className="btn small primary" onClick={() => decide(r, "approve")}>Approve</button>
                    <button className="btn small" onClick={() => decide(r, "reject")}>Turn down</button></>}
                  {r.task && <button className="btn small ghost" title="Governance demo" onClick={() => askAi(r)}><Bot size={13} /> Ask the AI to approve</button>}
                </td>
              </tr>
            );
          })}
          {!requests.length && <tr><td colSpan={4} className="empty">No requests yet. Use "Request headcount" to ask for more people.</td></tr>}
        </tbody>
      </table>
    </section>
  );
}
