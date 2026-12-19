// Exit cases: the F&F dashboard (cards, a table coloured by the F&F clock, delay reasons), a form for HR to start
// an exit, and one case's timeline. Every number comes from /api/exit_v2/dashboard, computed from the data.
import { useState } from "react";
import { api, fmtTime } from "../api";
import { useApp } from "../context";
import { usePoll } from "../hooks";

const STATUS: Record<string, [string, string]> = {
  on_time: ["On time", "ok"], amber: ["Due soon", "rule"], breached: ["Late", "seal"], not_started: ["Before last day", ""], ended: ["Stopped", ""],
};
const ROW_BG: Record<string, string> = { on_time: "transparent", amber: "var(--rule-soft)", breached: "var(--seal-soft)" };
const TASK_WORD: Record<string, string> = { done: "Done", open: "To do", blocked: "Stuck", locked: "Locked", not_open_yet: "Not open", not_needed: "—" };
const START_ROLES = ["hr_business_partner", "hr_head"];

export default function ExitCases({ arg }: { arg: string | null }) {
  const { user, go } = useApp();
  const [dash, reload, error] = usePoll<any>("/api/exit_v2/dashboard", 5000);
  const [reason, setReason] = useState<string | null>(null);
  const [showStart, setShowStart] = useState(false);
  const canStart = user.roles.some((r) => START_ROLES.includes(r));

  if (arg) return <CaseView id={arg} onBack={() => go("exit-cases")} />;
  if (error) return <div className="refusal">{error}</div>;
  if (!dash) return <div className="empty">Loading…</div>;
  const c = dash.cards;
  const rows = (dash.rows as any[]).filter((r) => !reason || r.delay_reasons.includes(reason));
  const maxReason = Math.max(1, ...dash.delay_reasons.map((r: any) => r.count));

  return (
    <>
      <div className="page-head">
        <h1>Exit cases</h1>
        <p>Every exit, from resignation or termination to the final settlement (F&F). F&F is due {dash.targets.fnf_target_days} days after the last working day (or as the employee's state rule says) and turns amber on day {dash.targets.fnf_amber_day}.</p>
      </div>

      <div className="grid g3" style={{ marginBottom: 16 }}>
        <Figure n={c.open_exits} l="open exits" />
        <Figure n={c.fnf_on_time_pct === null ? "—" : `${c.fnf_on_time_pct}%`} l={`F&F on time (of ${c.fnf_signed} signed)`} />
        <Figure n={c.avg_days_to_fnf ?? "—"} l="average days from last day to F&F" />
        <Figure n={c.breached} l="open exits past the F&F target" tone={c.breached ? "var(--seal)" : undefined} />
        <Figure n={c.amber} l="open exits due soon (amber)" tone={c.amber ? "#7c5a0b" : undefined} />
        <section className="panel panel-pad stack" style={{ gap: 8, justifyContent: "center" }}>
          <a className="btn" href="/api/exit_v2/dashboard.csv">Download as a spreadsheet (CSV)</a>
          {canStart && <button className="btn primary" onClick={() => setShowStart(!showStart)}>{showStart ? "Close the form" : "Start an exit"}</button>}
        </section>
      </div>

      {showStart && <StartForm onStarted={(id) => { setShowStart(false); reload(); go(`exit-cases/${id}`); }} />}

      <div className="split" style={{ alignItems: "flex-start" }}>
        <section className="panel">
          <div className="panel-pad row">
            <h2 style={{ margin: 0 }}>All exits</h2>
            <span className="spacer" />
            {reason && <button className="btn small ghost" onClick={() => setReason(null)}>Show all (filtered by one reason)</button>}
          </div>
          <table className="t">
            <thead><tr><th>Employee</th><th>Last day</th><th>F&F</th><th>Where it is</th><th>IT · Admin · HR Ops · Payroll</th></tr></thead>
            <tbody>
              {rows.map((r) => {
                const [label, tone] = STATUS[r.fnf_done ? (r.fnf_status === "on_time" ? "on_time" : "breached") : r.fnf_status] || ["", ""];
                return (
                  <tr key={r.id} className="click" style={{ background: r.fnf_done ? undefined : ROW_BG[r.fnf_status] }} onClick={() => go(`exit-cases/${r.id}`)}>
                    <td><b>{r.employee}</b><div className="small muted">{r.exit_type === "involuntary" ? `Involuntary · ${r.reason_label}` : "Resignation"}</div></td>
                    <td>{r.last_working_day || "not set"}</td>
                    <td><span className={`tag ${tone}`}>{r.fnf_done ? `Signed${label === "Late" ? " late" : ""}` : label}</span>
                      {r.days_after_last_day > 0 && <div className="small muted">day {r.days_after_last_day}</div>}
                      {r.fnf_due_on && !r.fnf_done && <div className="small muted">due {r.fnf_due_on}{r.fnf_rule ? ` · ${r.fnf_rule.state} rule, ${r.fnf_rule.days} days` : ""}</div>}</td>
                    <td>{r.stage}{r.why && r.why !== r.stage && <div className="small" style={{ color: r.fnf_status === "breached" ? "var(--seal)" : "var(--ink-2)" }}>{r.why}</div>}</td>
                    <td className="small">{["clearance_it", "clearance_admin", "clearance_hr_ops", "payroll_sign_off"].map((t) => TASK_WORD[r.tasks[t]] || r.tasks[t]).join(" · ")}</td>
                  </tr>
                );
              })}
              {!rows.length && <tr><td colSpan={5} className="empty">{reason ? "No open exit is stuck for this reason." : "No exits yet. Use Start an exit, or resign as Rahul in Chat."}</td></tr>}
            </tbody>
          </table>
        </section>

        <section className="panel panel-pad">
          <h2>Why cards are stuck</h2>
          <p className="sub">Open cards a team said it can't complete. Click a reason to filter the table.</p>
          <div className="stack" style={{ gap: 10 }}>
            {dash.delay_reasons.map((d: any) => (
              <button key={d.reason} className="metric-btn" style={{ textAlign: "left", opacity: reason && reason !== d.reason ? 0.5 : 1 }}
                onClick={() => setReason(reason === d.reason ? null : d.reason)} disabled={!d.count}>
                <div className="row small"><span>{d.label}</span><span className="spacer" /><b>{d.count}</b></div>
                <div className="bar"><span style={{ width: `${(100 * d.count) / maxReason}%`, background: "var(--warn)" }} /></div>
              </button>
            ))}
          </div>
        </section>
      </div>
    </>
  );
}

function Figure({ n, l, tone }: { n: any; l: string; tone?: string }) {
  return (
    <section className="panel panel-pad">
      <div className="figure"><span className="n" style={{ color: tone }}>{n}</span><span className="l">{l}</span></div>
    </section>
  );
}

function StartForm({ onStarted }: { onStarted: (id: string) => void }) {
  const [people] = usePoll<any[]>("/api/people?kind=employee", 0);
  const [handoffs] = usePoll<any[]>("/api/exit_v2/handoffs", 0);
  const [form, setForm] = useState<any>({ exit_type: "voluntary", person_id: "", reason: "", evidence_note: "", proposed_last_day: "", letter_text: "" });
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const set = (k: string, v: string) => setForm({ ...form, [k]: v });
  const involuntary = form.exit_type === "involuntary";

  async function start() {
    setBusy(true);
    setErr(null);
    try {
      const r = await api.post("/api/exit_v2/cases", form);
      onStarted(r.id);
    } catch (e: any) {
      setErr(e.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="panel panel-pad stack" style={{ marginBottom: 16, gap: 10 }}>
      <h2 style={{ margin: 0 }}>Start an exit</h2>
      {(handoffs || []).length > 0 && (
        <div className="notice small stack" style={{ gap: 6 }}>
          <b>From an improvement plan: start involuntary exit</b>
          {(handoffs || []).map((h) => (
            <div key={h.person_id} className="row">
              <span>{h.employee}{h.role_title ? `, ${h.role_title}` : ""} · plan closed {fmtTime(h.requested_at)}</span>
              <span className="spacer" />
              <button className="btn small" onClick={() => setForm({ ...form, person_id: h.person_id, exit_type: "involuntary", reason: "performance", evidence_note: h.evidence_note })}>Fill in the form</button>
            </div>
          ))}
        </div>
      )}
      <div className="row">
        <button className={`btn small ${!involuntary ? "primary" : ""}`} onClick={() => set("exit_type", "voluntary")}>Resignation</button>
        <button className={`btn small ${involuntary ? "primary" : ""}`} onClick={() => set("exit_type", "involuntary")}>Involuntary</button>
      </div>
      <label className="field">Employee
        <select value={form.person_id} onChange={(e) => set("person_id", e.target.value)}>
          <option value="">Pick a person</option>
          {(people || []).map((p) => <option key={p.id} value={p.id}>{p.display_name}{p.attrs?.role_title ? `, ${p.attrs.role_title}` : ""}</option>)}
        </select>
      </label>
      {involuntary ? (
        <>
          <label className="field">Reason
            <select value={form.reason} onChange={(e) => set("reason", e.target.value)}>
              <option value="">Pick a reason</option>
              <option value="performance">Performance</option>
              <option value="misconduct">Misconduct</option>
              <option value="absconding">Absconding</option>
              <option value="other">Other</option>
            </select>
          </label>
          <label className="field">Evidence note (the HR Head and Legal read this)
            <textarea rows={3} value={form.evidence_note} onChange={(e) => set("evidence_note", e.target.value)} placeholder="What happened, when, and what was tried first" />
          </label>
          <label className="field">Proposed last working day
            <input type="date" value={form.proposed_last_day} onChange={(e) => set("proposed_last_day", e.target.value)} />
          </label>
          <div className="small muted">The HR Head decides first, then Legal. Both must approve before anything else happens.</div>
        </>
      ) : (
        <label className="field">Resignation letter (optional)
          <textarea rows={2} value={form.letter_text} onChange={(e) => set("letter_text", e.target.value)} placeholder="Paste the letter. Anything that sounds like a complaint goes straight to the ethics officer." />
        </label>
      )}
      <div className="row">
        <button className="btn primary" disabled={busy || !form.person_id} onClick={start}>Start</button>
        {!involuntary && <span className="small muted">The manager, then HR, accept it in Approvals. The notice period comes from the rules.</span>}
      </div>
      {err && <div className="refusal">{err}</div>}
    </section>
  );
}

function CaseView({ id, onBack }: { id: string; onBack: () => void }) {
  const { user, toast } = useApp();
  const [c, reload, error] = usePoll<any>(`/api/exit_v2/cases/${id}`, 4000);
  if (error) return <div className="refusal">{error}</div>;
  if (!c) return <div className="empty">Loading…</div>;
  const [label, tone] = STATUS[c.fnf_status] || ["", ""];
  const canSend = user.roles.some((r) => START_ROLES.includes(r));

  async function sendLetters() {
    try {
      await api.post(`/api/exit_v2/cases/${id}/letters/send`, {});
      toast("Letters sent to the employee.");
      reload();
    } catch (e: any) {
      toast(e.message);
    }
  }

  return (
    <>
      <div className="page-head">
        <button className="btn small ghost" onClick={onBack}>Back to all exits</button>
        <h1>{c.employee}</h1>
        <p>{c.exit_type === "involuntary" ? `Involuntary exit · ${c.reason_label}` : "Resignation"} · started by {c.started_by} · last working day {c.last_working_day || "not set yet"}</p>
      </div>
      <div className="split" style={{ alignItems: "flex-start" }}>
        <section className="panel panel-pad stack" style={{ gap: 12 }}>
          <div className="row"><span className={`tag ${tone}`}>{c.fnf_done ? "F&F signed" : label}</span><span>{c.stage}</span></div>
          {c.why && c.why !== c.stage && <div className="notice small">{c.why}</div>}
          {c.evidence_note && <div className="small"><b>Evidence note:</b> {c.evidence_note}</div>}
          <table className="t">
            <thead><tr><th>Team</th><th>Card</th><th>State</th></tr></thead>
            <tbody>
              {c.tasks.map((t: any) => (
                <tr key={t.task}>
                  <td>{t.team}</td><td>{t.label}</td>
                  <td>{TASK_WORD[t.state] || t.state}
                    {t.state === "blocked" && <div className="small">{t.reason_label}{t.reason_text ? ` (${t.reason_text})` : ""}, said {t.blocked_by}</div>}
                    {t.state === "done" && <div className="small muted">{t.done_by}, {fmtTime(t.done_at)}</div>}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {c.letters && (
            <div className="stack" style={{ gap: 8 }}>
              <h2 style={{ margin: 0 }}>Letters</h2>
              <pre className="small" style={{ whiteSpace: "pre-wrap", margin: 0 }}>{c.letters.relieving_letter}</pre>
              <pre className="small" style={{ whiteSpace: "pre-wrap", margin: 0 }}>{c.letters.experience_letter}</pre>
              {c.letters.sent ? <div className="small muted">Sent by {c.letters.sent_by}, {fmtTime(c.letters.sent_at)}.</div>
                : canSend ? <button className="btn primary" onClick={sendLetters}>Send letters to the employee</button>
                : <div className="small muted">Waiting for HR to send.</div>}
            </div>
          )}
        </section>
        <section className="panel panel-pad">
          <h2>What happened</h2>
          <div className="stack" style={{ gap: 8 }}>
            {c.timeline.map((e: any, i: number) => (
              <div key={i} className="small"><span className="muted">{fmtTime(e.at)}</span><br />{e.text}</div>
            ))}
          </div>
        </section>
      </div>
    </>
  );
}
