import { t as say } from "../languages";
import { useState } from "react";
import { api } from "../api";
import { useApp } from "../context";
import { usePoll } from "../hooks";
import { More } from "../components/Pretty";

type Field = { field: string; label: string; kind: "number" | "yes_no" };
type Row = { state: string; jurisdiction: string; values: Record<string, any>; limits: Record<string, string>; people: number; open_exits: number };
type Overview = { ref: string; version: number; effective_from: string; fields: Field[]; rows: Row[]; clauses: any[]; versions: any[]; today: string };

const fmtDate = (d?: string | null) => (d ? new Date(d + "T00:00:00").toLocaleDateString("en-IN", { dateStyle: "medium" }) : "not set");
const show = (v: any) => (v === true ? "Yes" : v === false ? "No" : String(v));

export default function StateRules() {
  const { toast, go } = useApp();
  const [data, reload] = usePoll<Overview>("/api/state_rules", 0);
  const [edits, setEdits] = useState<Record<string, Record<string, any>> | null>(null);
  const [from, setFrom] = useState<string>("");
  const [check, setCheck] = useState<any>(null);
  const [busy, setBusy] = useState(false);

  if (!data) return <div className="empty">Loading the state rules…</div>;
  const editing = edits !== null;
  const value = (r: Row, f: string) => (edits?.[r.state]?.[f] ?? r.values[f]);
  function set(state: string, field: string, v: any) {
    setEdits({ ...(edits || {}), [state]: { ...((edits || {})[state] || {}), [field]: v } });
    setCheck(null);
  }
  async function runCheck() {
    setBusy(true);
    try { setCheck(await api.post("/api/state_rules/check", { edits, effective_from: from || null })); }
    catch (e: any) { setCheck({ ok: false, errors: [e.message] }); }
    finally { setBusy(false); }
  }
  async function makeLive() {
    setBusy(true);
    try {
      const r = await api.post("/api/state_rules/activate", { edits, effective_from: from || null });
      if (r.ok) {
        toast(`State rules version ${r.version} is live from ${fmtDate(r.effective_from)}. Cases already past their last day keep their rules.`);
        setEdits(null); setCheck(null); setFrom(""); reload();
      } else setCheck(r);
    } catch (e: any) { setCheck({ ok: false, errors: [e.message] }); }
    finally { setBusy(false); }
  }

  return (
    <>
      <div className="page-head">
        <h1>{say("State rules")}</h1>
        <p>Leave, Provident Fund, gratuity and the F&F deadline for each state where we have an office, and for the Dubai entity, where Indian law doesn't apply. Every value is checked against the law before it goes live.</p>
      </div>

      <section className="panel">
        <div className="panel-pad row">
          <h2 style={{ margin: 0 }}>Rules by state</h2>
          <span className="small muted">version {data.version}, in force since {fmtDate(data.effective_from)}</span>
          <span className="spacer" />
          {!editing && <button className="btn primary" onClick={() => setEdits({})}>Change the rules</button>}
          {editing && <>
            <label className="small muted row" style={{ gap: 6 }}>Starts on
              <input type="date" min={data.today} value={from || data.today} onChange={(e) => { setFrom(e.target.value); setCheck(null); }} />
            </label>
            <button className="btn ghost" onClick={() => { setEdits(null); setCheck(null); setFrom(""); }}>Cancel</button>
            <button className="btn" disabled={busy || !Object.keys(edits || {}).length} onClick={runCheck}>Check this change</button>
            <button className="btn primary" disabled={busy || !check?.ok} title={check?.ok ? "" : "Check the change first"} onClick={makeLive}>Make it live</button>
          </>}
        </div>
        <div style={{ overflowX: "auto" }}>
          <table className="t">
            <thead>
              <tr><th>State</th>{data.fields.map((f) => <th key={f.field}>{f.label}</th>)}<th>Affects</th></tr>
            </thead>
            <tbody>
              {data.rows.map((r) => (
                <tr key={r.state}>
                  <td><b>{r.state}</b><div className="small muted">{r.jurisdiction === "UAE" ? "UAE law (Dubai entity)" : "Indian law"}</div></td>
                  {data.fields.map((f) => {
                    const changed = edits?.[r.state]?.[f.field] !== undefined && edits[r.state][f.field] !== r.values[f.field];
                    return (
                      <td key={f.field} style={{ background: changed ? "var(--rule-soft)" : undefined }}>
                        {editing ? (
                          f.kind === "yes_no"
                            ? <select value={value(r, f.field) ? "yes" : "no"} onChange={(e) => set(r.state, f.field, e.target.value === "yes")}><option value="yes">Yes</option><option value="no">No</option></select>
                            : <input type="number" min={0} style={{ width: 70 }} value={value(r, f.field)} onChange={(e) => set(r.state, f.field, e.target.value === "" ? "" : Number(e.target.value))} />
                        ) : <span>{show(r.values[f.field])}</span>}
                        {r.limits[f.field] && <div className="small muted">law: {r.limits[f.field]}</div>}
                      </td>
                    );
                  })}
                  <td className="small">{r.people} people{r.open_exits ? <div className="muted">{r.open_exits} open exit{r.open_exits > 1 ? "s" : ""}</div> : null}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {check && (
        <section className="panel panel-pad stack" style={{ marginTop: 16 }}>
          {check.ok ? (
            <>
              <div className="notice"><b>Within the law.</b> This becomes version {check.version}, from {fmtDate(check.effective_from)}. Every state still passes the statutory limits.</div>
              <div>
                <h2 style={{ margin: "4px 0" }}>What changes</h2>
                <ul style={{ margin: 0 }}>{check.changes.map((c: any, i: number) => <li key={i}>{c.state}: {c.label.toLowerCase()} from {show(c.old)} to {show(c.new)}</li>)}</ul>
              </div>
              <div>
                <h2 style={{ margin: "4px 0" }}>Who it affects</h2>
                <p className="small" style={{ margin: 0 }}>{check.impact.states.map((s: any) => `${s.people} people in ${s.state}`).join(", ")}.{check.impact.leave_people ? ` Their next leave requests use the new entitlement.` : ""}</p>
                {check.impact.exit_cases_moving.length > 0 && (
                  <table className="t" style={{ marginTop: 8 }}>
                    <thead><tr><th>Exit case whose F&F date moves</th><th>Last day</th><th>F&F due now</th><th>F&F due after</th></tr></thead>
                    <tbody>{check.impact.exit_cases_moving.map((c: any) => (
                      <tr key={c.case_id} className="click" onClick={() => go(`exit-cases/${c.case_id}`)}>
                        <td><b>{c.employee}</b><div className="small muted">{c.state}</div></td><td>{fmtDate(c.last_working_day)}</td>
                        <td>{fmtDate(c.old_due)} ({c.old_days} days)</td><td><b>{fmtDate(c.new_due)}</b> ({c.new_days} days)</td>
                      </tr>))}
                    </tbody>
                  </table>
                )}
                {check.impact.exit_cases_pinned.length > 0 && (
                  <p className="small muted">Keep their date because their F&F clock is already running: {check.impact.exit_cases_pinned.map((c: any) => `${c.employee} (due ${fmtDate(c.old_due)})`).join(", ")}.</p>
                )}
              </div>
            </>
          ) : (
            <div className="refusal"><b>Not allowed.</b> {(check.errors || []).join(" · ")}</div>
          )}
        </section>
      )}

      <section className="panel panel-pad" style={{ marginTop: 16 }}>
        <More label="The laws these limits come from">
          <div className="stack" style={{ gap: 8 }}>
            {data.clauses.map((c: any) => <div key={c.id} className="small"><b>{c.id} · {c.title}.</b> {c.text}</div>)}
            <div className="small muted">Synthetic values for the demo; counsel to confirm each clause. Earlier versions: {data.versions.map((v: any) => `v${v.version} from ${fmtDate(v.effective_from)}`).join(", ")}.</div>
          </div>
        </More>
      </section>
    </>
  );
}
