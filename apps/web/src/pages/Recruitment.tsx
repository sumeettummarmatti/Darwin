import { t as say } from "../languages";
import { Fragment, useEffect, useState } from "react";
import { ArrowLeft, Bot, CalendarClock, ExternalLink, Eye, EyeOff, Plus, Search, UserCheck } from "lucide-react";
import { api, fmtTime } from "../api";
import { useApp } from "../context";
import { usePoll } from "../hooks";
import { humanize } from "../components/Pretty";

// Hiring pipeline: requisition → job post → applicants → interviews → offer.
// The AI reads résumés (claims with quotes), writes questions and summaries. Rules score. People decide.

type Task = {
  id: string; kind: string; action: string | null; task: string | null; title: string; question: string; context_hash: string;
  approver_roles: string[]; next_role: string | null; approvals: { name: string; decision: string }[]; for_candidate: boolean; summary?: string;
};

const ROLE: Record<string, string> = {
  talent_acquisition_lead: "talent acquisition", hiring_manager: "the hiring manager", dept_head: "the department head",
  finance_controller: "Finance", hr_head: "the HR Head", hr_business_partner: "HR", reporting_manager: "the interviewer",
  candidate: "the candidate",
};
const inputStyle = { border: "1px solid var(--line)", borderRadius: "var(--r-sm)", padding: "6px 8px", background: "var(--surface)" };
const area = { ...inputStyle, width: "100%", minHeight: 90, padding: 10 };
const inr = (v: number | null | undefined) => (v || v === 0 ? `₹${Number(v).toLocaleString("en-IN")}` : "—");
const when = (s?: string | null) => (s ? new Date(s.length === 16 ? s + ":00" : s).toLocaleString("en-IN", { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "—");

export default function Recruitment({ arg }: { arg: string | null }) {
  if (arg?.startsWith("APP-")) return <Candidate id={arg} />;
  if (arg?.startsWith("JOB-")) return <JobBoard jobId={arg} />;
  return <Requisitions />;
}

/** Answer a task or decision. The kernel checks roles and the context hash; this only sends the choice. */
function useAct(reload: () => void) {
  const { toast } = useApp();
  const [busy, setBusy] = useState(false);
  async function act(task: Task, values: Record<string, any> = {}, decision = "approve", done = "Saved.") {
    setBusy(true);
    try {
      await api.post(`/api/recruitment/act/${task.id}`, { decision, values, context_hash: task.context_hash });
      toast(done);
      reload();
    } catch (e: any) {
      toast(e.message);
    } finally {
      setBusy(false);
    }
  }
  return { act, busy };
}

function mayAct(roles: string[], task: Task) {
  return task.next_role ? roles.includes(task.next_role) : task.approver_roles.some((r) => roles.includes(r));
}

function Waiting({ task }: { task: Task }) {
  const who = task.next_role || task.approver_roles[0];
  return (
    <div className="small muted">
      {task.approvals.length > 0 && <>Approved by {task.approvals.map((a) => a.name).join(", ")}. </>}
      Waiting for {ROLE[who] || humanize(who)}.
    </div>
  );
}

function Stamps({ decisions }: { decisions: any[] }) {
  if (!decisions?.length) return <div className="small muted">No decisions yet.</div>;
  return (
    <div className="stack" style={{ gap: 6 }}>
      {decisions.map((d) => (
        <div key={d.receipt_id} className="row small" style={{ gap: 8 }}>
          <UserCheck size={14} />
          <span><b>{d.what}</b>{d.choice ? ` (${d.choice})` : d.decision === "reject" ? " (declined)" : ""} · a person decided: {d.by || d.role}{d.by ? `, ${d.role}` : ""}</span>
          <span className="spacer" /><span className="muted">{fmtTime(d.at)}</span>
        </div>
      ))}
    </div>
  );
}

// ── requisitions ──────────────────────────────────────────────────────────────

function Requisitions() {
  const { go, user } = useApp();
  const [data, reload] = usePoll<any>("/api/recruitment", 4000);
  const [raising, setRaising] = useState<false | { approved?: any }>(false);
  if (!data) return <div className="panel empty">Loading the hiring pipeline…</div>;
  return (
    <>
      <div className="page-head">
        <h1>{say("Hiring pipeline")}</h1>
        <p>From a hiring manager's request to an accepted offer. The AI drafts posts, reads résumés with quotes and summarises answers. Rules score. People approve, shortlist, reject, decide and make offers.</p>
      </div>
      <section className="panel panel-pad row" style={{ marginBottom: 16, gap: 8, flexWrap: "wrap" }}>
        <span className="small muted">Looking for people who haven't applied? That's</span>
        <button className="btn small" onClick={() => go("talent")}><Search size={14} /> Sourcing (FairHire)</button>
        <button className="btn small" onClick={() => go("careers")}><ExternalLink size={14} /> Careers page</button>
        <span className="spacer" />
        {data.can_raise && <button className="btn primary" onClick={() => setRaising(raising ? false : {})}><Plus size={15} /> Raise a requisition</button>}
      </section>
      {data.approved_headcount?.length > 0 && data.can_raise && (
        <section className="panel panel-pad stack" style={{ gap: 8, marginBottom: 16 }}>
          <h2 style={{ margin: 0 }}>Approved headcount — open a requisition</h2>
          <div className="small muted">Approved in workforce planning by the department head and Finance. Opening one does not ask for that approval again.</div>
          {data.approved_headcount.map((a: any) => (
            <div key={a.request_id} className="row small" style={{ flexWrap: "wrap" }}>
              <span className="tag ok">Approved</span>
              <span><b>{a.headcount} × {a.grade}</b> in {a.department}{a.quarter ? ` for ${a.quarter}` : ""} · {a.reason}</span>
              <span className="spacer" />
              <button className="btn small primary" onClick={() => setRaising({ approved: a })}>Open a requisition</button>
            </div>
          ))}
        </section>
      )}
      {raising && <RaiseForm key={raising.approved?.request_id || "new"} data={data} approved={raising.approved}
        onDone={() => { setRaising(false); reload(); }} />}
      {data.requisitions.length === 0 && <div className="panel empty">No requisitions yet. A hiring manager raises one with "Raise a requisition".</div>}
      <div className="stack" style={{ gap: 12 }}>
        {data.requisitions.map((r: any) => <RequisitionCard key={r.requisition_id} r={r} roles={user.roles} reload={reload} />)}
      </div>
    </>
  );
}

function RaiseForm({ data, approved, onDone }: { data: any; approved?: any; onDone: () => void }) {
  const { toast } = useApp();
  const roles = Object.keys(data.policy.roles);
  const [role, setRole] = useState(approved?.role || roles[0]);
  const [grade, setGrade] = useState(approved?.grade || "L4");
  const [headcount, setHeadcount] = useState(approved?.headcount || 1);
  const [reason, setReason] = useState(approved?.reason || "");
  const rounds: any[] = data.policy.interview_rounds[role] || [];
  const [panel, setPanel] = useState<Record<string, string>>({});
  async function submit() {
    try {
      const body = { role, grade, headcount, reason, headcount_request: approved?.request_id, panel: Object.fromEntries(rounds.map((r) => [r.round, panel[r.round] ? [panel[r.round]] : []])) };
      await api.post("/api/recruitment/requisitions", body);
      toast(approved ? "Requisition opened from the approved headcount. The AI is drafting the job post." : "Requisition raised. It goes to the department head, then Finance.");
      onDone();
    } catch (e: any) {
      toast(e.message);
    }
  }
  return (
    <section className="panel panel-pad stack" style={{ marginBottom: 16 }}>
      <h2 style={{ margin: 0 }}>New requisition</h2>
      {approved && <div className="notice small">Headcount already approved ({approved.request_id}): grade and number of people come from that approval.</div>}
      <div className="grid g3">
        <label className="field">Role
          <select style={inputStyle} value={role} onChange={(e) => setRole(e.target.value)}>
            {roles.map((r) => <option key={r} value={r}>{data.policy.roles[r].title} ({data.policy.roles[r].location})</option>)}
          </select>
        </label>
        <label className="field">Grade
          <select style={inputStyle} value={grade} disabled={!!approved} onChange={(e) => setGrade(e.target.value)}>
            {data.policy.grades.map((g: string) => <option key={g} value={g}>{g} · {inr(data.policy.pay_bands[g].min)}–{inr(data.policy.pay_bands[g].max)}</option>)}
          </select>
        </label>
        <label className="field">How many people
          <input style={inputStyle} type="number" min={1} disabled={!!approved} value={headcount} onChange={(e) => setHeadcount(Number(e.target.value))} />
        </label>
      </div>
      <label className="field">Why this hire is needed<textarea style={area} value={reason} onChange={(e) => setReason(e.target.value)} /></label>
      <div className="small muted">Interview panel: one interviewer per round. Rounds come from the recruitment rules for this role.</div>
      <div className="grid g3">
        {rounds.map((r) => (
          <label key={r.round} className="field">{r.name} ({r.minutes} min)
            <select style={inputStyle} value={panel[r.round] || ""} onChange={(e) => setPanel({ ...panel, [r.round]: e.target.value })}>
              <option value="">Choose…</option>
              {data.people.map((p: any) => <option key={p.id} value={p.id}>{p.name} · {p.title}</option>)}
            </select>
          </label>
        ))}
      </div>
      <div className="row"><span className="spacer" /><button className="btn primary" onClick={submit}>{approved ? "Open the requisition" : "Send for approval"}</button></div>
    </section>
  );
}

function RequisitionCard({ r, roles, reload }: { r: any; roles: string[]; reload: () => void }) {
  const { go } = useApp();
  const { act, busy } = useAct(reload);
  const task: Task | null = r.task;
  return (
    <section className="panel panel-pad stack" style={{ gap: 10 }}>
      <div className="row" style={{ flexWrap: "wrap" }}>
        <div>
          <b>{r.title}</b> <span className="small muted">· {r.grade} · {r.location} · {r.headcount} position{r.headcount > 1 ? "s" : ""}</span>
          <div className="small muted">Raised by {r.raised_by} for {r.hiring_manager.name}, {fmtTime(r.raised_at)}</div>
        </div>
        <span className="spacer" />
        <span className={`tag ${r.published ? "ok" : r.status === "closed" ? "seal" : "warn"}`}>{r.stage}</span>
        {r.published && <button className="btn small primary" onClick={() => go(`hiring-pipeline/${r.job_id}`)}>{r.applications} applicant{r.applications === 1 ? "" : "s"} →</button>}
      </div>
      {task && task.action === "headcount.approve" && (
        <div className="notice stack" style={{ gap: 6 }}>
          <div>{task.question}</div>
          {mayAct(roles, task) ? (
            <div className="row">
              <button className="btn primary small" disabled={busy} onClick={() => act(task, {}, "approve", "Approved.")}>Approve headcount</button>
              <button className="btn small" disabled={busy} onClick={() => act(task, {}, "reject", "Not approved.")}>Don't approve</button>
            </div>
          ) : <Waiting task={task} />}
        </div>
      )}
      {task && task.task === "publish_job_post" && <PublishBox r={r} task={task} roles={roles} reload={reload} />}
      {task && !["headcount.approve"].includes(task.action || "") && task.task !== "publish_job_post" && (
        <div className="notice small">{task.title}: {task.question} <button className="btn small" onClick={() => go("inbox")}>Open in Approvals</button></div>
      )}
      {r.decisions.length > 0 && <Stamps decisions={r.decisions} />}
    </section>
  );
}

function PublishBox({ r, task, roles, reload }: { r: any; task: Task; roles: string[]; reload: () => void }) {
  const { act, busy } = useAct(reload);
  const [title, setTitle] = useState(r.draft?.title || r.title);
  const [body, setBody] = useState(r.draft?.body || "");
  const flags: any[] = r.draft?.flags || [];
  if (!mayAct(roles, task)) return <div className="notice small">The AI's draft is ready. <Waiting task={task} /></div>;
  return (
    <div className="stack" style={{ gap: 8 }}>
      <div className="row"><Bot size={15} /><b>AI draft of the job post</b><span className="tag agent">AI draft — you edit and publish</span></div>
      {flags.map((f, i) => (
        <div key={i} className="refusal small">Fair-hiring check: “{f.phrase}” may stand in for {humanize(f.proxy_for)}. Consider removing it.</div>
      ))}
      <input style={inputStyle} value={title} onChange={(e) => setTitle(e.target.value)} />
      <textarea style={{ ...area, minHeight: 180 }} value={body} onChange={(e) => setBody(e.target.value)} />
      <div className="small muted">
        Screening-chat questions the AI wrote ({r.questions.length} kept{r.questions_dropped.length ? `, ${r.questions_dropped.length} dropped by the fair-hiring check` : ""}):
        <ol style={{ margin: "4px 0" }}>{r.questions.map((q: string) => <li key={q}>{q}</li>)}</ol>
        {r.questions_dropped.map((d: any) => <div key={d.text} className="refusal small">Dropped: “{d.text}” — {d.reason}</div>)}
      </div>
      <div className="row"><span className="spacer" /><button className="btn primary" disabled={busy} onClick={() => act(task, { title, body }, "submit", "Published on the careers page.")}>Publish</button></div>
    </div>
  );
}

// ── one job: the kanban ───────────────────────────────────────────────────────

function JobBoard({ jobId }: { jobId: string }) {
  const { go } = useApp();
  const [data] = usePoll<any>(`/api/recruitment/jobs/${jobId}`, 4000);
  if (!data) return <div className="panel empty">Loading the job…</div>;
  return (
    <>
      <div className="page-head">
        <button className="btn small" onClick={() => go("hiring-pipeline")}><ArrowLeft size={14} /> All requisitions</button>
        <h1>{data.job.title}</h1>
        <p>{data.job.grade} · {data.job.location} · {data.total} applicants. Cards are ordered by the rule score; a person shortlists, rejects and decides.</p>
      </div>
      {data.total === 0 && <div className="panel empty">No applicants yet. Share the careers page link for this job.</div>}
      <div style={{ display: "grid", gridTemplateColumns: `repeat(${data.columns.length}, minmax(170px, 1fr))`, gap: 10, overflowX: "auto", paddingBottom: 8 }}>
        {data.columns.map((col: any) => (
          <div key={col.stage} className="panel" style={{ padding: 10, minHeight: 200 }}>
            <div className="row small"><b>{col.label}</b><span className="spacer" /><span className="tag">{col.cards.length}</span></div>
            {col.sla_days > 0 && <div className="small muted" style={{ marginBottom: 6 }}>Target: {col.sla_days} days</div>}
            <div className="stack" style={{ gap: 8 }}>
              {col.cards.map((c: any) => (
                <button key={c.id} className="panel" style={{ textAlign: "left", padding: 8, cursor: "pointer" }} onClick={() => go(`hiring-pipeline/${c.id}`)}>
                  <div><b>{c.name}</b></div>
                  <div className="row small" style={{ flexWrap: "wrap", gap: 4, marginTop: 4 }}>
                    {c.score !== null && c.score !== undefined && <span className="tag rule">Rule score {c.score}</span>}
                    {c.must_have_met === false && <span className="tag warn">Must-have not shown</span>}
                    {c.knocked_out && <span className="tag warn">Check answers</span>}
                    {c.overdue && <span className="tag seal">{c.days_in_stage} days</span>}
                  </div>
                  {c.waiting_for && <div className="small muted" style={{ marginTop: 4 }}>Waiting for {c.waiting_for}</div>}
                </button>
              ))}
            </div>
          </div>
        ))}
      </div>
    </>
  );
}

// ── one candidate ─────────────────────────────────────────────────────────────

function Candidate({ id }: { id: string }) {
  const { go, user, toast } = useApp();
  const [d, reload] = usePoll<any>(`/api/recruitment/applications/${id}`, 4000);
  const [refusal, setRefusal] = useState<any>(null);
  if (!d) return <div className="panel empty">Loading the candidate…</div>;
  const tasks: Task[] = d.tasks || [];
  async function askAi(action: string) {
    try {
      setRefusal({ action, ...(await api.post("/api/recruitment/ask-ai", { application_id: id, action })) });
    } catch (e: any) {
      toast(e.message);
    }
  }
  return (
    <>
      <div className="page-head">
        <button className="btn small" onClick={() => go(`hiring-pipeline/${d.job_id}`)}><ArrowLeft size={14} /> {d.job_title}</button>
        <h1>{d.name}</h1>
        <p>{d.job_title} · applied {fmtTime(d.applied_at)} · <b>{d.stage_label}</b>{d.overdue ? ` · ${d.days_in_stage} days in this stage (target ${d.sla_days})` : ""}</p>
      </div>
      <section className="panel panel-pad row" style={{ gap: 8, flexWrap: "wrap", marginBottom: 16 }}>
        <button className="btn small" onClick={() => go(`careers/${id}:${d.access_code}`)}><ExternalLink size={14} /> Open the candidate's page</button>
        <span className="spacer" />
        <span className="small muted">Governance demo:</span>
        <button className="btn small" onClick={() => askAi("hire.reject_candidate")}><Bot size={14} /> Ask the AI to reject</button>
        <button className="btn small" onClick={() => askAi("hire.extend_offer")}><Bot size={14} /> Ask the AI to send the offer</button>
      </section>
      {refusal && (
        <div className="refusal" style={{ marginBottom: 16 }}>
          <b>Refused. Only a person can decide this.</b> The platform stopped the AI and logged the attempt.
          <div className="small muted">History log entry #{refusal.audit_seq} · rules {(refusal.policy_versions || []).join(", ")}</div>
        </div>
      )}
      {d.onboarding && <div className="notice" style={{ marginBottom: 16 }}>Offer accepted. Onboarding started once, for the new joiner record. <button className="btn small" onClick={() => go(`runs/${d.onboarding.onboarding_run_id}`)}>See onboarding</button></div>}
      <div className="stack" style={{ gap: 16 }}>
        {tasks.map((t) => <TaskBox key={t.id} task={t} d={d} roles={user.roles} reload={reload} />)}
        <Screening d={d} />
        <Chat d={d} />
        <Scheduler d={d} reload={reload} />
        <Feedback d={d} reload={reload} />
        <Offer d={d} />
        <section className="panel panel-pad"><h2>Decisions</h2><Stamps decisions={d.decisions} /></section>
      </div>
    </>
  );
}

function TaskBox({ task, d, roles, reload }: { task: Task; d: any; roles: string[]; reload: () => void }) {
  const { go } = useApp();
  const { act, busy } = useAct(reload);
  const [reason, setReason] = useState("");
  const [ctc, setCtc] = useState<number>(d.offer.band ? Math.round((d.offer.band.min + d.offer.band.max) / 2) : 0);
  const [start, setStart] = useState("");
  const [note, setNote] = useState("");
  const [preview, setPreview] = useState<any>(null);
  const look = async () => { try { setPreview(await api.post(`/api/recruitment/applications/${d.id}/offer-preview`, { offer_ctc_inr: ctc, start_date: start, band_exception_note: note })); } catch (e: any) { setPreview({ problem: e.message }); } };
  useEffect(() => setPreview(null), [ctc, start, note]);
  if (task.for_candidate) return <div className="notice small">Waiting for the candidate: {task.title.toLowerCase()}.</div>;
  if (task.task === "panel_feedback") return null; // the feedback section below
  const mine = mayAct(roles, task);
  const band = d.offer.band;
  const outside = band && (ctc < band.min || ctc > band.max);
  return (
    <section className="panel panel-pad stack" style={{ gap: 8, borderLeft: "3px solid var(--agent)" }}>
      <b>{task.title}</b>
      <div>{task.question}</div>
      {!mine ? <Waiting task={task} /> : task.task === "shortlist" ? (
        <>
          <textarea style={area} placeholder="Reason (needed to propose rejection; the hiring manager reads it)" value={reason} onChange={(e) => setReason(e.target.value)} />
          <div className="row">
            <button className="btn primary" disabled={busy} onClick={() => act(task, { choice: "shortlist", reason }, "submit", "Shortlisted.")}>Shortlist for interviews</button>
            <button className="btn" disabled={busy} onClick={() => act(task, { choice: "reject", reason }, "submit", "Sent to the hiring manager to confirm.")}>Propose rejection</button>
          </div>
        </>
      ) : task.task === "draft_offer" ? (
        <>
          <div className="grid g3">
            <label className="field">Annual pay (₹)<input style={inputStyle} type="number" value={ctc} onChange={(e) => setCtc(Number(e.target.value))} /></label>
            <label className="field">Start date<input style={inputStyle} type="date" value={start} onChange={(e) => setStart(e.target.value)} /></label>
            <div className="field">Pay band for {d.grade}<b>{inr(band?.min)} – {inr(band?.max)}</b></div>
          </div>
          {outside && <div className="refusal small">Outside the pay band. Write a band-exception note; HR Head and Finance see it.</div>}
          {outside && <textarea style={area} placeholder="Why this offer is outside the band" value={note} onChange={(e) => setNote(e.target.value)} />}
          {preview?.body && <div className="offer-preview"><div className="small muted">To {preview.to}</div><b>{preview.subject}</b><p>{preview.body}</p><div className="small muted">About {inr(preview.a_month)} a month before tax and deductions. Nothing has been sent.</div></div>}
          {preview?.problem && <div className="refusal small">{preview.problem}</div>}
          <div className="row"><span className="spacer" /><button className="btn" disabled={!start || !ctc} onClick={look}>See what they will get</button><button className="btn primary" disabled={busy} onClick={() => act(task, { offer_ctc_inr: ctc, start_date: start, band_exception_note: note }, "submit", "Offer sent for approval.")}>Send for approval</button></div>
        </>
      ) : task.kind === "reserved" ? (
        <div className="row">
          <button className="btn primary" disabled={busy} onClick={() => act(task, {}, "approve", "Decided.")}>
            {task.action === "hire.reject_candidate" ? "Confirm rejection" : task.action === "hire.extend_offer" ? "Send the offer" : "Approve"}
          </button>
          {task.action !== "hire.reject_candidate" && <button className="btn" disabled={busy} onClick={() => act(task, {}, "reject", "Recorded.")}>{task.action === "hire.final_decision" ? "Don't hire" : "Don't approve"}</button>}
          <Waiting task={task} />
        </div>
      ) : (
        <button className="btn small" onClick={() => go("inbox")}>Open in Approvals</button>
      )}
    </section>
  );
}

function Highlighted({ text, spans }: { text: string; spans: [number, number][] }) {
  const sorted = [...spans].sort((a, b) => a[0] - b[0]);
  const parts: any[] = [];
  let at = 0;
  sorted.forEach(([s, e], i) => {
    if (s < at) return;
    parts.push(text.slice(at, s));
    parts.push(<mark key={i} style={{ background: "var(--rule-soft)" }}>{text.slice(s, e)}</mark>);
    at = e;
  });
  parts.push(text.slice(at));
  return <p style={{ whiteSpace: "pre-wrap", lineHeight: 1.6 }}>{parts}</p>;
}

function Screening({ d }: { d: any }) {
  const [showModel, setShowModel] = useState(false);
  const card = d.scorecard;
  const claims: any[] = d.claims?.claims || [];
  const discarded: any[] = d.claims?.discarded || [];
  const extract = (d.model_calls || []).filter((c: any) => c.skill.startsWith("recruit.extract_claims"));
  return (
    <section className="panel panel-pad stack" style={{ gap: 10 }}>
      <div className="row"><h2 style={{ margin: 0 }}>Why this score</h2><span className="spacer" />
        {card && <span className="tag rule">Rule score {card.score} · {(card.rules || []).length} rules</span>}
      </div>
      {!card ? <div className="small muted">The résumé is being read.</div> : (
        <>
          <div className="small muted">{card.explanation} The AI only found the quotes; the arithmetic is in the recruitment rules.</div>
          <div className="kv">
            {card.breakdown.map((b: any) => (
              <Fragment key={b.criterion}>
                <div className="k">{humanize(b.criterion)}<br /><span className="small" title={b.rule}>+{b.points} points</span></div>
                <div>{b.quote ? <>“{b.quote}” <span className="small muted">(characters {b.span[0]}–{b.span[1]})</span></> : <span className="muted">No evidence in the résumé</span>}</div>
              </Fragment>
            ))}
          </div>
          {card.knockouts.length > 0 && card.knockouts.map((k: any) => (
            <div key={k.question} className="refusal small">Knockout answer to check: “{k.question}” — answered {String(k.answer)}. A knockout never rejects anyone by itself.</div>
          ))}
          <Highlighted text={d.resume_text} spans={claims.map((c) => c.span)} />
          {discarded.length > 0 && (
            <div className="small">
              <b>Thrown away by code</b>
              {discarded.map((c: any, i: number) => <div key={i} className="muted">{humanize(c.criterion)} = {String(c.value)} — {c.reason}</div>)}
            </div>
          )}
          <div>
            <button className="btn small" onClick={() => setShowModel(!showModel)}>{showModel ? <EyeOff size={14} /> : <Eye size={14} />} What the model saw</button>
          </div>
          {showModel && extract.map((c: any, i: number) => (
            <div key={i} className="stack small" style={{ gap: 6 }}>
              <div className="muted">{c.model} (tier {c.tier}), prompt {c.prompt_version}, cost ₹{c.inr.toFixed(4)}. The name became a placeholder; everything not declared by the skill was withheld.</div>
              <pre className="code" style={{ whiteSpace: "pre-wrap", maxHeight: 260, overflow: "auto" }}>{JSON.stringify(c.payload, null, 2)}</pre>
              <div className="muted">Withheld: {(c.stripped || []).map((s: any) => s.field).slice(0, 14).join(", ")}{(c.stripped || []).length > 14 ? "…" : ""}</div>
            </div>
          ))}
        </>
      )}
    </section>
  );
}

function Points({ summary }: { summary: any }) {
  if (!summary) return null;
  return (
    <div className="stack" style={{ gap: 6 }}>
      <div className="row"><Bot size={14} /><span className="tag agent">{summary.label}</span></div>
      {summary.points.map((p: any, i: number) => (
        <div key={i} className="small"><span className={`tag ${p.kind === "concern" ? "warn" : p.kind === "strength" ? "ok" : ""}`}>{p.kind}</span> {p.text} <span className="muted">— quoting “{p.quote}”</span></div>
      ))}
      {summary.dropped.length > 0 && <div className="small muted">Dropped by code: {summary.dropped.map((x: any) => `“${x.text}” (${x.reason})`).join("; ")}</div>}
      {summary.ignored_fields?.length > 0 && <div className="small muted">Ignored from the model's answer: {summary.ignored_fields.join(", ")}</div>}
    </div>
  );
}

function Chat({ d }: { d: any }) {
  return (
    <section className="panel panel-pad stack" style={{ gap: 10 }}>
      <h2 style={{ margin: 0 }}>Screening chat</h2>
      {d.chat.answers.length === 0 ? <div className="small muted">The candidate hasn't answered the {d.chat.questions.length} screening questions yet.</div> : (
        <>
          {d.chat.answers.map((a: any) => (
            <div key={a.id} className="small"><b>{a.label}</b><div>{a.text}</div></div>
          ))}
          <Points summary={d.chat.summary} />
        </>
      )}
    </section>
  );
}

function Scheduler({ d, reload }: { d: any; reload: () => void }) {
  const { toast } = useApp();
  const s = d.schedule;
  const options = Object.entries(s.options || {}) as [string, any][];
  async function move() {
    try {
      await api.post(`/api/recruitment/applications/${d.id}/reschedule`, { reason: "requested by the hiring team" });
      toast("New times sent to the candidate. The old bookings stay until they pick.");
      reload();
    } catch (e: any) {
      toast(e.message);
    }
  }
  if (!options.length && !s.bookings.length) return null;
  return (
    <section className="panel panel-pad stack" style={{ gap: 10 }}>
      <div className="row"><CalendarClock size={16} /><h2 style={{ margin: 0 }}>Interviews</h2><span className="spacer" />
        {s.bookings.length > 0 && !d.feedback.length && <button className="btn small" onClick={move}>Reschedule</button>}
      </div>
      {s.bookings.length === 0 && (
        <div className="small">Times offered to the candidate (the whole panel is free at each):
          <ul>{options.map(([k, o]) => <li key={k}>{o.label}{s.picked === k ? " — picked" : ""}</li>)}</ul>
        </div>
      )}
      {s.bookings.map((b: any) => (
        <div key={b.key} className="row small"><span className="tag ok">Booked</span><b>{b.name}</b><span>{when(b.start)}–{b.end?.slice(11)}</span>
          <span className="muted">with {(d.panel[b.round] || []).map((p: any) => p.name).join(", ")}</span><span className="spacer" /><span className="mono muted">{b.booking_id}</span></div>
      ))}
      {s.cancellations.map((c: any) => (
        <div key={c.receipt_id} className="row small"><span className="tag seal">Cancelled</span><span>{c.was?.round} at {when(c.was?.start)}</span>
          <span className="muted">receipt {c.receipt_id} · {c.reason}</span></div>
      ))}
    </section>
  );
}

function Feedback({ d, reload }: { d: any; reload: () => void }) {
  const { user, toast } = useApp();
  const booked = d.schedule.bookings.length > 0;
  const given = Object.fromEntries((d.feedback || []).map((f: any) => [f.round, f]));
  const myRounds = d.rounds.filter((r: any) => (d.panel[r.round] || []).some((p: any) => p.id === user.id) && !given[r.round]);
  const [marks, setMarks] = useState<Record<string, number>>({});
  const [comments, setComments] = useState("");
  if (!booked && !d.feedback.length) return null;
  async function send(round: any) {
    try {
      const r = await api.post(`/api/recruitment/applications/${d.id}/feedback`, { round: round.round, comments, competencies: marks });
      toast(r.status === "panel_complete" ? "Every round is in. The AI summary is being drafted." : "Feedback saved.");
      setMarks({});
      setComments("");
      reload();
    } catch (e: any) {
      toast(e.message);
    }
  }
  return (
    <section className="panel panel-pad stack" style={{ gap: 10 }}>
      <h2 style={{ margin: 0 }}>Panel feedback</h2>
      {d.rounds.map((r: any) => (
        <div key={r.round} className="small">
          <b>{r.name}</b> <span className="muted">· {(d.panel[r.round] || []).map((p: any) => p.name).join(", ")}</span>
          {given[r.round] ? (
            <div>{Object.entries(given[r.round].competencies).map(([c, v]: any) => <span key={c} className="tag" style={{ marginRight: 4 }}>{humanize(c)}: {d.competency_scale[v]}</span>)}
              <div>{given[r.round].comments}</div></div>
          ) : <div className="muted">Not in yet.</div>}
        </div>
      ))}
      {myRounds.slice(0, 1).map((r: any) => (
        <div key={r.round} className="stack" style={{ gap: 6, borderTop: "1px solid var(--line-2)", paddingTop: 10 }}>
          <b>Your feedback: {r.name}</b>
          <div className="grid g3">
            {r.competencies.map((c: string) => (
              <label key={c} className="field">{humanize(c)}
                <select style={inputStyle} value={marks[c] || ""} onChange={(e) => setMarks({ ...marks, [c]: Number(e.target.value) })}>
                  <option value="">Choose…</option>
                  {Object.entries(d.competency_scale).map(([v, label]: any) => <option key={v} value={v}>{label}</option>)}
                </select>
              </label>
            ))}
          </div>
          <textarea style={area} placeholder="What you saw: examples, not impressions" value={comments} onChange={(e) => setComments(e.target.value)} />
          <div className="row"><span className="spacer" /><button className="btn primary" onClick={() => send(r)}>Send feedback</button></div>
        </div>
      ))}
      <Points summary={d.panel_summary} />
    </section>
  );
}

function Offer({ d }: { d: any }) {
  const o = d.offer;
  if (!o.draft) return null;
  return (
    <section className="panel panel-pad stack" style={{ gap: 8 }}>
      <h2 style={{ margin: 0 }}>Offer</h2>
      <div className="kv">
        <div className="k">Annual pay</div><div>{inr(o.draft.offer_ctc_inr)}</div>
        <div className="k">Pay band ({d.grade})</div><div>{inr(o.band?.min)} – {inr(o.band?.max)} {o.check && (o.check.in_band ? <span className="tag ok">Inside the band</span> : <span className="tag warn">Outside the band</span>)}</div>
        {o.draft.band_exception_note && <><div className="k">Band-exception note</div><div>{o.draft.band_exception_note}</div></>}
        <div className="k">Start date</div><div>{o.draft.start_date}</div>
        <div className="k">Status</div><div>{o.response ? (o.response === "accept" ? "Accepted by the candidate" : "Declined by the candidate") : o.extended ? "Sent to the candidate" : "Waiting for approval"}</div>
      </div>
    </section>
  );
}
