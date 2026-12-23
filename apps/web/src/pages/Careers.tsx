import { t as say } from "../languages";
import { useState } from "react";
import { ArrowLeft, Bot, Briefcase, UserCheck } from "lucide-react";
import { api, fmtTime } from "../api";
import { useApp } from "../context";
import { usePoll } from "../hooks";

// Careers: a public-style job board (synthetic), the application form, and each candidate's own page.
// The candidate page opens with the application's access code: #/careers/APP-0001:code

const inputStyle = { border: "1px solid var(--line)", borderRadius: "var(--r-sm)", padding: "8px 10px", background: "var(--surface)", width: "100%" };
const area = { ...inputStyle, minHeight: 90 };
const inr = (v: number | null | undefined) => (v ? `₹${Number(v).toLocaleString("en-IN")}` : "—");

export default function Careers({ arg }: { arg: string | null }) {
  if (arg?.startsWith("APP-")) {
    const [id, code] = arg.split(":");
    return <Status id={id} code={code || ""} />;
  }
  if (arg?.startsWith("JOB-")) {
    const [jobId, referral] = arg.split(":");
    return <Apply jobId={jobId} referral={referral} />;
  }
  return <Board />;
}

function Board() {
  const { go, toast } = useApp();
  const [shared, reload] = usePoll<any>("/api/referrals", 10000);
  async function refer(jobId: string) {
    try {
      const r = await api.post(`/api/referrals/${jobId}`, {});
      const link = `${window.location.origin}${window.location.pathname}${r.links.find((l: any) => l.job_id === jobId).route}`;
      await navigator.clipboard?.writeText(link).then(() => toast("Link copied. Send it to your friend."), () => toast(link));
      reload();
    } catch (e: any) {
      toast(e.message);
    }
  }
  const [data] = usePoll<any>("/api/recruitment/careers", 10000);
  return (
    <>
      <div className="page-head">
        <h1>{say("Careers")}</h1>
        <p>Open roles at TBO (synthetic demo). Anyone can apply, including colleagues. We only ask for what the job needs.</p>
      </div>
      {!data && <div className="panel empty">Loading open roles…</div>}
      {data && data.jobs.length === 0 && <div className="panel empty">No open roles right now. Jobs appear here once a recruiter publishes them.</div>}
      <div className="stack" style={{ gap: 12 }}>
        {data?.jobs.map((j: any) => (
          <section key={j.job_id} className="panel panel-pad row">
            <Briefcase size={18} />
            <div><b>{j.title}</b><div className="small muted">{j.location} · grade {j.grade}</div><Shared link={shared?.links.find((l: any) => l.job_id === j.job_id)} /></div>
            <span className="spacer" />
            <button className="btn" onClick={() => refer(j.job_id)}>Refer a friend</button>
            <button className="btn primary" onClick={() => go(`careers/${j.job_id}`)}>Read and apply</button>
          </section>
        ))}
      </div>
    </>
  );
}

// Counts only. Who applied, and how it went, is between them and the hiring team.
function Shared({ link }: { link?: any }) {
  if (!link) return null;
  return <div className="small">You shared this. {link.applied ? `${link.applied} applied${link.joined ? `, ${link.joined} hired` : ""}.` : "Nobody has applied with your link yet."}</div>;
}

function Apply({ jobId, referral }: { jobId: string; referral?: string }) {
  const { go, toast } = useApp();
  const [job] = usePoll<any>(`/api/recruitment/careers/${jobId}`, 0);
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [resume, setResume] = useState("");
  const [answers, setAnswers] = useState<Record<string, any>>({});
  const [busy, setBusy] = useState(false);
  if (!job) return <div className="panel empty">Loading the job…</div>;
  async function submit() {
    setBusy(true);
    try {
      const r = await api.post(`/api/recruitment/careers/${jobId}/apply`, { name, email, resume_text: resume, answers, referral });
      toast(r.duplicate ? "You had already applied; here is your application." : "Application sent.");
      go(`careers/${r.application_id}:${r.access_code}`);
    } catch (e: any) {
      toast(e.message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <div className="page-head">
        <button className="btn small" onClick={() => go("careers")}><ArrowLeft size={14} /> All roles</button>
        <h1>{job.title}</h1>
        <p>{job.location} · grade {job.grade}</p>
      </div>
      <div className="grid g2" style={{ alignItems: "start" }}>
        <section className="panel panel-pad"><p style={{ whiteSpace: "pre-wrap", lineHeight: 1.6, margin: 0 }}>{job.body}</p></section>
        <section className="panel panel-pad stack" style={{ gap: 10 }}>
          <h2 style={{ margin: 0 }}>Apply</h2>
          <div className="notice small">
            By applying you agree that TBO uses what you send for this job only. We never ask your age, gender, family,
            religion, caste, disability, photograph or college. An AI reads your résumé for job-related facts and quotes
            them; a person makes every decision.
          </div>
          {referral && <div className="notice small">A colleague sent you this link. They will see that one more person applied, not that it was you. The hiring team is not told you were referred.</div>}
          <label className="field">Your name<input style={inputStyle} value={name} onChange={(e) => setName(e.target.value)} /></label>
          <label className="field">Email (synthetic, e.g. name@example.net)<input style={inputStyle} value={email} onChange={(e) => setEmail(e.target.value)} /></label>
          <label className="field">Résumé (paste the text)<textarea style={{ ...area, minHeight: 160 }} value={resume} onChange={(e) => setResume(e.target.value)} /></label>
          {job.knockout_questions.map((q: any) => (
            <label key={q.field} className="field">{q.ask}
              {q.kind === "number" ? (
                <input style={inputStyle} type="number" min={0} value={answers[q.field] ?? ""} onChange={(e) => setAnswers({ ...answers, [q.field]: e.target.value })} />
              ) : (
                <select style={inputStyle} value={answers[q.field] === undefined ? "" : String(answers[q.field])} onChange={(e) => setAnswers({ ...answers, [q.field]: e.target.value === "true" })}>
                  <option value="">Choose…</option><option value="true">Yes</option><option value="false">No</option>
                </select>
              )}
            </label>
          ))}
          <div className="row"><span className="spacer" /><button className="btn primary" disabled={busy} onClick={submit}>Send application</button></div>
        </section>
      </div>
    </>
  );
}

function Status({ id, code }: { id: string; code: string }) {
  const { toast } = useApp();
  const [s, reload, error] = usePoll<any>(`/api/recruitment/status/${id}?code=${encodeURIComponent(code)}`, 4000);
  if (error && !s) return <div className="panel empty">This link isn't valid for that application. Use the link you were given when you applied.</div>;
  if (!s) return <div className="panel empty">Loading your application…</div>;
  async function send(task: string, values: any, done: string) {
    try {
      await api.post(`/api/recruitment/status/${id}/${task}`, { code, values });
      toast(done);
      reload();
    } catch (e: any) {
      toast(e.message);
    }
  }
  const task = s.task;
  return (
    <>
      <div className="page-head">
        <h1>Your application</h1>
        <p>{s.name} · {s.job_title} · <b>{s.stage === "closed" ? "Closed" : s.stage_label}</b></p>
      </div>
      <div className="small muted" style={{ marginBottom: 12 }}>Keep this page's link: it is how you come back. Application {id}.</div>
      <div className="stack" style={{ gap: 16 }}>
        {task?.task === "screening_chat" && <ScreeningChat questions={s.questions} onSend={(answers) => send("screening_chat", { answers }, "Thank you. Your answers are with the recruiter.")} />}
        {task?.task === "pick_slot" && (
          <section className="panel panel-pad stack" style={{ gap: 8 }}>
            <h2 style={{ margin: 0 }}>{task.title}</h2>
            <div>{task.question}</div>
            {Object.entries(s.options).map(([k, o]: any) => (
              <button key={k} className="btn" style={{ justifyContent: "flex-start" }} onClick={() => send("pick_slot", { slot: k }, "Booked. You'll get the times by email.")}>{o.label}</button>
            ))}
          </section>
        )}
        {task?.task === "offer_response" && s.offer && (
          <section className="panel panel-pad stack" style={{ gap: 8 }}>
            <h2 style={{ margin: 0 }}>Your offer</h2>
            <div>{inr(s.offer.offer_ctc_inr)} a year, starting {s.offer.start_date}.</div>
            <div className="row">
              <button className="btn primary" onClick={() => send("offer_response", { response: "accept" }, "Welcome aboard! Onboarding has started.")}>Accept the offer</button>
              <button className="btn" onClick={() => send("offer_response", { response: "decline" }, "Thanks for letting us know.")}>Decline</button>
            </div>
          </section>
        )}
        {s.bookings.length > 0 && (
          <section className="panel panel-pad stack" style={{ gap: 6 }}>
            <h2 style={{ margin: 0 }}>Your interviews</h2>
            {s.bookings.map((b: any) => <div key={b.start} className="small"><b>{b.name}</b> · {fmtTime(b.start + ":00")}</div>)}
          </section>
        )}
        {s.withdrawn && <div className="refusal">This offer has been withdrawn. The hiring team will be in touch with you.</div>}
        {s.onboarding_started && !s.withdrawn && <div className="notice">You accepted. Your onboarding has started: IT, Admin and Payroll are getting ready for your first day.</div>}
        {s.work_email && !s.withdrawn && <section className="panel panel-pad stack" style={{ gap: 8 }}>
          <h2 style={{ margin: 0 }}>Set up your sign-in</h2>
          <p style={{ margin: 0 }}>Your work email is <b>{s.work_email}</b>. We'll email you a one-time code, and you choose your own password.</p>
          <div><button className="btn primary" onClick={async () => { sessionStorage.setItem("first-day-email", s.work_email); await api.post("/api/auth/logout"); location.assign("/"); }}>Set up my sign-in</button></div>
        </section>}
        <section className="panel panel-pad stack" style={{ gap: 6 }}>
          <h2 style={{ margin: 0 }}>What has happened</h2>
          <div className="row small"><UserCheck size={14} />Application received {s.decisions.length === 0 ? "— nothing decided yet" : ""}</div>
          {s.decisions.map((d: any) => (
            <div key={d.receipt_id} className="row small" style={{ gap: 8 }}>
              <UserCheck size={14} /><span><b>{d.what}</b>{d.role === "You" ? " — by you" : ` — a person decided (${d.role})`}</span>
              <span className="spacer" /><span className="muted">{fmtTime(d.at)}</span>
            </div>
          ))}
          {s.stage === "closed" && <div className="small">The team has decided not to take this application further. That decision was made by a person, not by the AI.</div>}
        </section>
      </div>
    </>
  );
}

function ScreeningChat({ questions, onSend }: { questions: string[]; onSend: (answers: string[]) => void }) {
  const [answers, setAnswers] = useState<string[]>([]);
  const [draft, setDraft] = useState("");
  const n = answers.length;
  const done = n >= questions.length;
  return (
    <section className="panel panel-pad stack" style={{ gap: 10 }}>
      <h2 style={{ margin: 0 }}>A few questions about your work</h2>
      <div className="small muted">The questions were written by an AI from the job post and checked by code so they only ask about work. A recruiter reads your answers.</div>
      <div className="stack" style={{ gap: 8 }}>
        {questions.slice(0, Math.min(n + 1, questions.length)).map((q, i) => (
          <div key={i} className="stack" style={{ gap: 4 }}>
            <div className="row small" style={{ gap: 6 }}><Bot size={14} /><span>{q}</span></div>
            {answers[i] && <div className="small" style={{ alignSelf: "flex-end", background: "var(--line-2)", padding: "6px 10px", borderRadius: 10, maxWidth: "80%" }}>{answers[i]}</div>}
          </div>
        ))}
      </div>
      {!done ? (
        <div className="row">
          <input style={inputStyle} placeholder="Type your answer" value={draft} onChange={(e) => setDraft(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter" && draft.trim()) { setAnswers([...answers, draft.trim()]); setDraft(""); } }} />
          <button className="btn primary" disabled={!draft.trim()} onClick={() => { setAnswers([...answers, draft.trim()]); setDraft(""); }}>Answer</button>
        </div>
      ) : (
        <div className="row"><button className="btn" onClick={() => setAnswers([])}>Start again</button><span className="spacer" /><button className="btn primary" onClick={() => onSend(answers)}>Send my answers</button></div>
      )}
    </section>
  );
}
