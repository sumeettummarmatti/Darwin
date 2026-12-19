import { t as say } from "../languages";
import { useState } from "react";
import { api } from "../api";
import { useApp } from "../context";
import { usePoll } from "../hooks";

// My time: check in and out, the last 30 days, holidays, corrections, and (for managers) the team today.
// Every status on this page is worked out by the attendance rules on the server.
const STATUS: Record<string, [string, string]> = {
  present: ["Present", "ok"], half_day: ["Half day", "rule"], short: ["Short day", "rule"], incomplete: ["Missing a time", "seal"],
  absent: ["Absent", "seal"], leave: ["On leave", "agent"], off: ["Day off", ""], not_yet: ["Not checked in", ""], checked_in: ["Checked in", "ok"],
};
const STATE: Record<string, [string, string]> = { waiting: ["Waiting for your manager", "rule"], approved: ["Approved", "ok"], turned_down: ["Turned down", "seal"] };
const hours = (m: number) => `${Math.floor(m / 60)}h ${String(m % 60).padStart(2, "0")}m`;
const date = (d: string) => new Date(`${d}T00:00:00`).toLocaleDateString("en-IN", { weekday: "short", day: "numeric", month: "short" });
const newKey = () => `att-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
const Tag = ({ of, map }: { of: string; map: Record<string, [string, string]> }) => <span className={`tag ${map[of]?.[1] || ""}`}>{map[of]?.[0] || of}</span>;

export default function Attendance() {
  const { toast } = useApp();
  const [data, reload, error] = usePoll<any>("/api/attendance", 5000);
  const [team] = usePoll<any[]>("/api/attendance/team", 5000);
  const [place, setPlace] = useState("office");
  const [fix, setFix] = useState<any>(null);
  if (error) return <div className="refusal">{error}</div>;
  if (!data) return <div className="empty">Loading your time…</div>;
  const { today, totals } = data;

  async function clock(direction: "in" | "out") {
    try { await api.post("/api/attendance/clock", { direction, place }); toast(direction === "in" ? "Checked in." : "Checked out."); reload(); }
    catch (e: any) { toast(e.message); }
  }

  return (
    <>
      <div className="page-head"><h1>{say("My time")}</h1><p>{data.shift}. Late, half days and overtime are worked out by {data.policy}. We record the place you choose, never your location.</p></div>
      {data.may_record && (
        <section className="panel panel-pad row time-now">
          <div><b>{date(today.day)}</b><div><Tag of={today.status} map={STATUS} />{today.time_in && <span className="small muted"> In at {today.time_in}{today.time_out ? `, out at ${today.time_out}` : ""}</span>}</div></div>
          <span className="spacer" />
          {!today.time_in && <>
            <select value={place} onChange={(e) => setPlace(e.target.value)} aria-label="Where are you working from?">
              {Object.entries(data.places).map(([id, label]) => <option key={id} value={id}>{label as string}</option>)}
            </select>
            <button className="btn primary" onClick={() => clock("in")}>Check in</button></>}
          {today.time_in && !today.time_out && <button className="btn primary" onClick={() => clock("out")}>Check out</button>}
        </section>
      )}
      <div className="split main-first">
        <section className="panel">
          <div className="panel-pad"><h2 style={{ margin: 0 }}>Last {data.days.length} days</h2>
            <p className="small muted" style={{ margin: "4px 0 0" }}>{totals.present} full days, {totals.late} late, {totals.unpaid_days} unpaid, {hours(totals.overtime_minutes)} overtime. Average day {hours(totals.average_minutes)}.</p></div>
          <table className="t">
            <thead><tr><th>Day</th><th>In</th><th>Out</th><th>Worked</th><th>Result</th><th /></tr></thead>
            <tbody>{data.days.map((d: any) => (
              <tr key={d.day}>
                <td>{date(d.day)}</td><td>{d.time_in || ""}</td><td>{d.time_out || ""}</td><td>{d.worked_minutes ? hours(d.worked_minutes) : ""}</td>
                <td><Tag of={d.status} map={STATUS} />{d.late_minutes > 0 && <span className="small muted"> {d.late_minutes} min late</span>}{d.corrected && <span className="small muted"> Corrected</span>}</td>
                <td>{["incomplete", "absent", "short"].includes(d.status) && !data.requests.some((r: any) => r.day === d.day && r.state === "waiting") && <button className="btn small" onClick={() => setFix({ ...d, key: newKey() })}>Fix this day</button>}</td>
              </tr>))}
            </tbody>
          </table>
        </section>
        <div className="stack" style={{ gap: 16 }}>
          {fix && <Correction key={fix.key} day={fix} data={data} onClose={() => setFix(null)} onSent={() => { setFix(null); reload(); toast("Sent to your manager."); }} />}
          {!!data.requests.length && <section className="panel panel-pad stack"><h2 style={{ margin: 0 }}>My corrections</h2>
            {data.requests.map((r: any) => <Asked key={r.id} r={r} />)}</section>}
          {!!team?.length && <section className="panel panel-pad stack"><h2 style={{ margin: 0 }}>My team today</h2>
            {team.map((t) => <div key={t.person_id} className="row small"><span>{t.name}</span><span className="spacer" /><Tag of={t.status} map={STATUS} /></div>)}</section>}
          <section className="panel panel-pad stack"><h2 style={{ margin: 0 }}>Holidays ahead</h2>
            {data.holidays.map((h: any) => <div key={h.day} className="row small"><span>{h.name}{h.kind === "optional" && <span className="muted"> (optional)</span>}</span><span className="spacer" /><span className="muted">{date(h.day)}</span></div>)}</section>
        </div>
      </div>
    </>
  );
}

function Asked({ r }: { r: any }) {
  const [answer, setAnswer] = useState("");
  const askAi = async () => { const a = await api.post<any>(`/api/attendance/requests/${r.id}/ask-ai-to-approve`); setAnswer(a.refused ? "Refused. Only your manager can decide this, and the attempt is in the history log." : "Not refused. Open the history log."); };
  return <div className="small stack" style={{ gap: 8 }}><div className="row"><span>{date(r.day)}, {r.time_in} to {r.time_out}</span><span className="spacer" /><Tag of={r.state} map={STATE} /></div>
    {r.state === "waiting" && <button className="btn small ghost" onClick={askAi}>Ask the AI to approve it</button>}{answer && <div className="refusal small">{answer}</div>}</div>;
}

function Correction({ day, data, onClose, onSent }: { day: any; data: any; onClose: () => void; onSent: () => void }) {
  const [form, setForm] = useState({ time_in: day.time_in || "09:30", time_out: day.time_out || "18:30", reason: "forgot", note: "" });
  const [error, setError] = useState("");
  const set = (field: string) => (e: any) => setForm({ ...form, [field]: e.target.value });
  async function send() {
    try { await api.post("/api/attendance/requests", { ...form, day: day.day, idempotency_key: day.key }); onSent(); } catch (e: any) { setError(e.message); }
  }
  return (
    <section className="panel panel-pad stack time-fix">
      <h2 style={{ margin: 0 }}>Fix {date(day.day)}</h2>
      <label>Started<input type="time" value={form.time_in} onChange={set("time_in")} /></label>
      <label>Finished<input type="time" value={form.time_out} onChange={set("time_out")} /></label>
      <label>Why<select value={form.reason} onChange={set("reason")}>{Object.entries(data.reasons).map(([id, l]) => <option key={id} value={id}>{l as string}</option>)}</select></label>
      <label>Note for your manager (optional)<textarea rows={2} value={form.note} onChange={set("note")} /></label>
      {error && <div className="refusal small">{error}</div>}
      <div className="row"><button className="btn primary" onClick={send}>Send to my manager</button><button className="btn ghost" onClick={onClose}>Cancel</button></div>
    </section>
  );
}
