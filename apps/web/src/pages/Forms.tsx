import { t as say } from "../languages";
import { useState } from "react";
import { ChevronRight, Plus, Trash2 } from "lucide-react";
import { api } from "../api";
import { useApp } from "../context";
import { usePoll } from "../hooks";

// Forms: fill one in, see where yours are, act on those sent to you, and, for HR, make a new form without code.
const newKey = () => `fo-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
const nice = (d: string) => new Date(d).toLocaleDateString("en-IN", { day: "numeric", month: "short" });
const STATE: Record<string, [string, string]> = { waiting: ["Waiting for approval", "warn"], with_team: ["With the team", "rule"], done: ["Done", "ok"], turned_down: ["Turned down", "seal"] };
type Question = { label: string; kind: string; needed: boolean; choices: string[] };

export default function Forms() {
  const { go, toast } = useApp();
  const [data, reload, error] = usePoll<any>("/api/forms", 8000);
  const [open, setOpen] = useState<string | null>(null);
  const [making, setMaking] = useState(false);
  if (error) return <div className="refusal">{error}</div>;
  if (!data) return <div className="empty">Loading the forms…</div>;
  const post = async (path: string, body: any, said: string) => { try { await api.post(`/api/forms${path}`, body); toast(said); reload(); return ""; } catch (e: any) { return e.message as string; } };
  const form = data.forms.find((f: any) => f.id === open);
  if (making) return <Make data={data} onSave={(b) => post("", b, "The form is open to everyone.")} onClose={() => setMaking(false)} />;
  if (form) return <Fill key={form.id} form={form} onSend={(b) => post(`/${form.id}/send`, b, "Your form is sent.")} onClose={() => setOpen(null)} />;
  return (
    <>
      <div className="page-head row"><h1>{say("Forms")}</h1><span className="spacer" />{data.can_make && <button className="btn primary" onClick={() => setMaking(true)}><Plus size={16} /> Make a form</button>}</div>
      <div className="org-units">{data.forms.map((f: any) => <section key={f.id} className="panel panel-pad form-card"><h2>{f.title}</h2><p className="small muted">{f.questions.length} {f.questions.length === 1 ? "question" : "questions"}. {f.approver === "none" ? `Goes straight to ${f.team_label}.` : `${f.approver_label === "HR" ? "HR approves" : "Your manager approves"}, then ${f.team_label} acts on it.`}</p>
        <div className="row"><button className="btn" onClick={() => setOpen(f.id)}>Fill in <ChevronRight size={15} /></button>{data.can_make && <><span className="spacer" /><button className="btn small ghost" onClick={async () => { const problem = await post(`/${f.id}/close`, {}, "The form is closed."); if (problem) toast(problem); }}>Close form</button></>}</div></section>)}</div>
      {!data.forms.length && <div className="empty">No forms are open.</div>}
      <List title="Waiting for you to approve" rows={data.to_approve} action={() => <button className="btn small primary" onClick={() => go("inbox")}>Decide in Approvals</button>} />
      <List title="For your team to act on" rows={data.for_team} action={(r) => r.state === "with_team" && <button className="btn small" onClick={async () => { const problem = await post(`/answers/${r.id}/finish`, {}, "Marked as done."); if (problem) toast(problem); }}>Mark as done</button>} />
      <List title="Forms you sent" rows={data.mine} />
    </>
  );
}

function List({ title, rows, action }: { title: string; rows: any[]; action?: (r: any) => any }) {
  if (!rows.length) return null;
  return <section className="panel panel-pad" style={{ marginTop: 16 }}><h2 style={{ margin: 0, fontSize: 18 }}>{title}</h2>{rows.map((r) => <div key={r.id} className="row award-row"><div><b>{r.title}</b> <span className="small muted">{r.name}, {nice(r.at)}</span>
    {r.answers.map((a: any) => <div key={a.question} className="small"><span className="muted">{a.question}</span> {a.answer}</div>)}</div><span className="spacer" /><span className={`tag ${STATE[r.state][1]}`}>{STATE[r.state][0]}</span>{action?.(r)}</div>)}</section>;
}

function Field({ q, value, set }: { q: Question; value: string; set: (v: string) => void }) {
  const options = q.kind === "yesno" ? ["Yes", "No"] : q.choices;
  return <label>{q.label}{!q.needed && <span className="muted small"> (if you like)</span>}
    {q.kind === "long" ? <textarea rows={3} maxLength={1000} value={value} onChange={(e) => set(e.target.value)} /> : q.kind === "choice" || q.kind === "yesno" ? <select value={value} onChange={(e) => set(e.target.value)}><option value="">Choose one</option>{options.map((c) => <option key={c}>{c}</option>)}</select>
      : <input type={q.kind === "number" ? "number" : q.kind === "date" ? "date" : "text"} step="any" maxLength={1000} value={value} onChange={(e) => set(e.target.value)} />}</label>;
}

function Fill({ form, onSend, onClose }: { form: any; onSend: (b: any) => Promise<string>; onClose: () => void }) {
  const [answers, setAnswers] = useState<string[]>(form.questions.map(() => ""));
  const [key] = useState(newKey);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const submit = async () => { setBusy(true); const problem = await onSend({ answers, idempotency_key: key }); setBusy(false); setError(problem); if (!problem) onClose(); };
  return <><div className="page-head"><h1>{form.title}</h1></div><section className="panel panel-pad stack time-fix form-fill">
    {form.questions.map((q: Question, i: number) => <Field key={i} q={q} value={answers[i]} set={(v) => setAnswers(answers.map((a, n) => (n === i ? v : a)))} />)}
    {error && <div className="refusal small">{error}</div>}<div className="row"><button className="btn primary" disabled={busy || form.questions.some((q: Question, i: number) => q.needed && !answers[i].trim())} onClick={submit}>Send form</button><button className="btn ghost" onClick={onClose}>Back to forms</button></div></section></>;
}

function Make({ data, onSave, onClose }: { data: any; onSave: (b: any) => Promise<string>; onClose: () => void }) {
  const blank: Question = { label: "", kind: "text", needed: true, choices: [] };
  const [form, setForm] = useState({ title: "", approver: "manager", team: "hr_ops", questions: [blank] });
  const [error, setError] = useState("");
  const change = (i: number, part: Partial<Question>) => setForm({ ...form, questions: form.questions.map((q, n) => (n === i ? { ...q, ...part } : q)) });
  const save = async () => { const problem = await onSave(form); setError(problem); if (!problem) onClose(); };
  const select = (label: string, field: "approver" | "team", options: any) => <label>{label}<select value={form[field]} onChange={(e) => setForm({ ...form, [field]: e.target.value })}>{Object.entries(options).map(([id, l]) => <option key={id} value={id}>{l as string}</option>)}</select></label>;
  return <><div className="page-head"><h1>Make a form</h1></div><div className="hours-two"><section className="panel panel-pad stack time-fix">
    <label>Name of the form<input maxLength={80} value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} /></label><div className="hours-dates">{select("Who approves it?", "approver", data.approvers)}{select("Who acts on it?", "team", data.teams)}</div>
    {form.questions.map((q, i) => <div key={i} className="form-question stack"><label>Question {i + 1}<input maxLength={200} value={q.label} onChange={(e) => change(i, { label: e.target.value })} /></label>
      <div className="row"><select aria-label={`Kind of answer for question ${i + 1}`} value={q.kind} onChange={(e) => change(i, { kind: e.target.value, choices: e.target.value === "choice" ? ["", ""] : [] })}>{Object.entries(data.kinds).map(([id, l]) => <option key={id} value={id}>{l as string}</option>)}</select>
        <label className="pay-choice small"><input type="checkbox" checked={q.needed} onChange={(e) => change(i, { needed: e.target.checked })} />Must be answered</label><span className="spacer" />{form.questions.length > 1 && <button className="btn small ghost" aria-label={`Remove question ${i + 1}`} onClick={() => setForm({ ...form, questions: form.questions.filter((_, n) => n !== i) })}><Trash2 size={15} /></button>}</div>
      {q.kind === "choice" && <label>Choices, one on each line<textarea rows={3} value={q.choices.join("\n")} onChange={(e) => change(i, { choices: e.target.value.split("\n") })} /></label>}</div>)}
    {form.questions.length < 12 && <div><button className="btn small" onClick={() => setForm({ ...form, questions: [...form.questions, blank] })}><Plus size={14} /> Add a question</button></div>}
    {error && <div className="refusal small">{error}</div>}<div className="row"><button className="btn primary" disabled={!form.title.trim() || !form.questions[0].label.trim()} onClick={save}>Open the form to everyone</button><button className="btn ghost" onClick={onClose}>Back to forms</button></div></section>
    <section className="panel panel-pad stack time-fix" aria-label="Preview"><h2>{form.title || "Your form"}</h2><fieldset disabled aria-hidden className="form-preview stack">{form.questions.map((q, i) => <Field key={i} q={{ ...q, label: q.label || `Question ${i + 1}`, choices: q.choices.filter(Boolean) }} value="" set={() => {}} />)}</fieldset><p className="small muted" style={{ margin: 0 }}>This is how people will see it.</p></section></div></>;
}
