import { t as say } from "../languages";
import { useState } from "react";
import { api } from "../api";
import { humanize } from "../components/Pretty";
import { useApp } from "../context";
import { usePoll } from "../hooks";

// My interviews: the rounds this person runs. Feedback is written here, before anyone else's can be read.
const when = (d: string) => new Date(d).toLocaleString("en-IN", { weekday: "short", day: "numeric", month: "long", hour: "numeric", minute: "2-digit" });
const STATE: Record<string, [string, string]> = { due: ["Feedback due", "warn"], next: ["Coming up", ""], done: ["Feedback in", "ok"], closed: ["Closed", ""] };

export default function Interviews() {
  const [data, reload, failed] = usePoll<any>("/api/recruitment/interviews", 8000);
  if (failed) return <div className="refusal">{failed}</div>;
  if (!data) return <div className="empty">Loading your interviews…</div>;
  const due = data.interviews.filter((i: any) => i.state === "due").length;
  return <><div className="page-head"><h1>{say("My interviews")}</h1><p>{due ? `${due} waiting for your feedback. ` : ""}You see other interviewers' feedback once yours is in.</p></div>
    <div className="stack" style={{ gap: 16 }}>{data.interviews.map((i: any) => <One key={i.application_id + i.round} i={i} scale={data.scale} reload={reload} />)}{!data.interviews.length && <div className="empty">No interviews are booked for you.</div>}</div></>;
}

function One({ i, scale, reload }: { i: any; scale: Record<string, string>; reload: () => void }) {
  const { go, toast } = useApp();
  const [open, setOpen] = useState(false);
  const [marks, setMarks] = useState<Record<string, number>>({});
  const [comments, setComments] = useState("");
  const [error, setError] = useState("");
  const ready = i.competencies.every((c: string) => marks[c]) && comments.trim().length >= 20;
  const send = async () => { try { await api.post(`/api/recruitment/applications/${i.application_id}/feedback`, { round: i.round, competencies: marks, comments }); toast("Feedback saved."); reload(); } catch (e: any) { setError(e.message); } };
  return <section className="panel panel-pad stack"><div className="row"><div><h2 style={{ margin: 0 }}>{i.candidate}</h2><div className="small muted">{i.job_title}, {i.round_name}</div></div><span className="spacer" /><span className={`tag ${STATE[i.state][1]}`}>{STATE[i.state][0]}</span></div>
    <div className="row"><b>{when(i.start)}</b><span className="spacer" /><button className="btn small" onClick={() => go(`hiring-pipeline/${i.application_id}`)}>Open application</button>{i.state === "due" && !open && <button className="btn small primary" onClick={() => setOpen(true)}>Write feedback</button>}</div>
    <div className="small muted">Look for: {i.competencies.map((c: string) => humanize(c).toLowerCase()).join(", ")}</div>{i.comments && <p className="fb-words">{i.comments}</p>}
    {open && !i.comments && <div className="stack time-fix"><div className="row dash-form">{i.competencies.map((c: string) => <label key={c}>{humanize(c)}<select value={marks[c] || ""} onChange={(e) => setMarks({ ...marks, [c]: Number(e.target.value) })}><option value="">Choose</option>{Object.entries(scale).map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></label>)}</div>
      <label>What you saw, with examples<textarea rows={4} value={comments} onChange={(e) => setComments(e.target.value)} /></label>{error && <div className="refusal small">{error}</div>}<div className="row"><button className="btn primary" disabled={!ready} onClick={send}>Send feedback</button><button className="btn ghost" onClick={() => setOpen(false)}>Cancel</button></div></div>}</section>;
}
