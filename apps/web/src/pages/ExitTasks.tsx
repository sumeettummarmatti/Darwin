import { t as say } from "../languages";
// Exit tasks: the clearance cards for the signed-in person's team (IT, Admin, HR Ops) and Payroll's F&F sign-off.
// "Mark done" is a decision only a person in that team can make; "Can't complete" asks for a reason from the rules.
import { useState } from "react";
import { api, fmtTime } from "../api";
import { useApp } from "../context";
import { usePoll } from "../hooks";

const STATE_TAG: Record<string, [string, string]> = {
  open: ["To do", "agent"],
  blocked: ["Can't complete", "warn"],
  locked: ["Waiting for IT, Admin and HR Ops", ""],
  done: ["Done", "ok"],
};
const FNF_TAG: Record<string, [string, string]> = {
  on_time: ["F&F on time", "ok"], amber: ["F&F due soon", "rule"], breached: ["F&F late", "seal"], not_started: ["Before last day", ""],
};

export default function ExitTasks() {
  const { user, toast } = useApp();
  const [data, reload, error] = usePoll<any>("/api/exit_v2/tasks", 4000);
  const cards: any[] = data?.cards || [];

  return (
    <>
      <div className="page-head">
        <h1>{say("Exit tasks")}</h1>
        <p>Your team's part of each exit. Mark a card done when it is done, or say why it can't be. Payroll's sign-off opens once IT, Admin and HR Ops have all finished.</p>
      </div>
      {error && <div className="refusal">{error}</div>}
      {data && !cards.length && (
        <div className="panel empty">
          Nothing for {user.name.split(" ")[0]} right now. Cards appear a few days before someone's last working day, for IT, Admin, HR Ops and Payroll.
        </div>
      )}
      <div className="grid g2">
        {cards.map((c) => <Card key={`${c.case_id}-${c.task}`} c={c} reasons={data.delay_reasons} onDone={(msg) => { toast(msg); reload(); }} />)}
      </div>
    </>
  );
}

function Card({ c, reasons, onDone }: { c: any; reasons: any[]; onDone: (msg: string) => void }) {
  const [mode, setMode] = useState<"idle" | "cant">("idle");
  const [reason, setReason] = useState("");
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [label, tone] = STATE_TAG[c.state] || [c.state, ""];
  const [fnfLabel, fnfTone] = FNF_TAG[c.fnf_status] || ["", ""];
  const actionable = c.state === "open" || c.state === "blocked";

  async function send(outcome: "done" | "cant_complete") {
    setBusy(true);
    setErr(null);
    try {
      await api.post(`/api/exit_v2/cases/${c.case_id}/tasks/${c.task}`, { outcome, reason: reason || null, reason_text: text });
      setMode("idle");
      onDone(outcome === "done" ? `Marked done: ${c.label}.` : "Noted. HR and the dashboard can see why.");
    } catch (e: any) {
      setErr(e.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="panel panel-pad stack" style={{ gap: 10 }}>
      <div className="row">
        <span className={`tag ${tone}`}>{label}</span>
        <span className="small muted">{c.team}</span>
        <span className="spacer" />
        {c.state !== "done" && fnfLabel && <span className={`tag ${fnfTone}`}>{fnfLabel}</span>}
      </div>
      <div>
        <b>{c.label}</b>
        <div className="small">{c.employee}{c.role_title ? `, ${c.role_title}` : ""} · last working day {c.last_working_day || "not set yet"}</div>
      </div>
      {c.state === "blocked" && (
        <div className="notice small">{c.blocked_by} said it can't be completed: <b>{c.reason_label}</b>{c.reason_text ? ` (${c.reason_text})` : ""}, {fmtTime(c.blocked_at)}.</div>
      )}
      {c.state === "done" && <div className="small muted">Done by {c.done_by || "someone"} on {fmtTime(c.done_at)}.</div>}
      {c.state === "locked" && <div className="small muted">This opens when IT, Admin and HR Ops have finished their cards.</div>}

      {actionable && mode === "idle" && (
        <div className="row">
          <button className="btn primary" disabled={busy} onClick={() => send("done")}>Mark done</button>
          <button className="btn" disabled={busy} onClick={() => setMode("cant")}>Can't complete</button>
        </div>
      )}
      {actionable && mode === "cant" && (
        <div className="stack" style={{ gap: 8 }}>
          <label className="field">Why not?
            <select value={reason} onChange={(e) => setReason(e.target.value)}>
              <option value="">Pick a reason</option>
              {reasons.map((r) => <option key={r.reason} value={r.reason}>{r.label}</option>)}
            </select>
          </label>
          <label className="field">A few words{reason === "other" ? "" : " (optional)"}
            <input value={text} onChange={(e) => setText(e.target.value)} placeholder="e.g. employee not answering calls since Monday" />
          </label>
          <div className="row">
            <button className="btn primary" disabled={busy || !reason} onClick={() => send("cant_complete")}>Save</button>
            <button className="btn ghost" onClick={() => setMode("idle")}>Cancel</button>
          </div>
        </div>
      )}
      {err && <div className="refusal">{err}</div>}
    </section>
  );
}
