import { t as say } from "../languages";
import { useState } from "react";
import { Bell, Check } from "lucide-react";
import { api } from "../api";
import { readFile } from "../files";
import { useApp } from "../context";
import { usePoll } from "../hooks";

// New joiners. A joiner sees a countdown and a short list; HR sees everyone who is about to join and starts many at once.
const nice = (d: string) => new Date(`${d}T00:00:00`).toLocaleDateString("en-IN", { weekday: "long", day: "numeric", month: "long" });
const inDays = (n: number) => (n < 0 ? "Date has passed" : n === 0 ? "Today" : n === 1 ? "Tomorrow" : `In ${n} days`);

export default function Joiners() {
  const [data, reload, error] = usePoll<any>("/api/joiners", 6000);
  if (error) return <div className="refusal">{error}</div>;
  if (!data) return <div className="empty">Loading new joiners…</div>;
  return data.mine ? <Welcome me={data.mine} tasks={data.tasks} sections={data.sections} reload={reload} /> : <Office data={data} reload={reload} />;
}

function Welcome({ me, tasks, sections, reload }: { me: any; tasks: any[]; sections: any[]; reload: () => void }) {
  const [text, setText] = useState<Record<string, string>>({});
  const [error, setError] = useState("");
  const left = tasks.filter((t) => me.answers[t.id] === undefined).length;
  const all = tasks.length + sections.length;
  const send = async (id: string, answer = "") => { try { await api.post(`/api/joiners/me/${id}`, { answer }); setError(""); reload(); } catch (e: any) { setError(e.message); } };
  return (
    <>
      <section className="welcome"><div><h1>Welcome, {me.name.split(" ")[0]}</h1><p>You join as {me.role} on {nice(me.joins)}.{me.manager && ` ${me.manager} is your manager.`}{me.buddy && ` ${me.buddy} is your buddy.`}</p></div>
        <div className="welcome-days"><b>{Math.max(me.days, 0)}</b><span>{me.days === 1 ? "day to go" : "days to go"}</span></div></section>
      {me.reminded && me.left > 0 && <div className="notice row" style={{ marginTop: 16 }}><Bell size={16} aria-hidden /> {me.reminded.by_name} asked you to finish this before your first day.</div>}
      <div className="joiner-progress" style={{ marginTop: 16 }}><div role="progressbar" aria-valuemin={0} aria-valuemax={all} aria-valuenow={all - me.left} aria-label="How much is done"><i style={{ width: `${(100 * (all - me.left)) / all}%` }} /></div><span className="small">{all - me.left} of {all} done</span></div>
      <section className="panel panel-pad" style={{ marginTop: 16 }}><h2 style={{ marginTop: 0 }}>Your details</h2><p className="small muted" style={{ margin: 0 }}>Only you and HR see these.</p>
        {sections.map((s) => <Section key={s.id} section={s} sent={me.sections[s.id]} reload={reload} me={me.person_id} />)}</section>
      <section className="panel panel-pad" style={{ marginTop: 16 }}><h2 style={{ marginTop: 0 }}>{left ? `${left} ${left === 1 ? "thing" : "things"} to do before then` : "This list is finished."}</h2>
        <ol className="joiner-list">{tasks.map((t) => { const done = me.answers[t.id] !== undefined; return (
          <li key={t.id} className={done ? "done" : ""}><i>{done && <Check size={13} aria-label="Done" />}</i><div className="time-fix"><b>{t.title}</b><div className="small muted">{t.note}</div>
            {t.answer === "choice" ? <div className="row" role="group" aria-label={t.title}>{t.options.map((o: string) => <button key={o} aria-pressed={me.answers[t.id] === o} className={`btn small ${me.answers[t.id] === o ? "primary" : ""}`} onClick={() => send(t.id, o)}>{o}</button>)}</div>
              : t.answer === "text" ? <div className="row"><input aria-label={t.title} maxLength={300} value={text[t.id] ?? me.answers[t.id] ?? ""} onChange={(e) => setText({ ...text, [t.id]: e.target.value })} /><button className="btn small" onClick={() => send(t.id, text[t.id] ?? me.answers[t.id] ?? "")}>{done ? "Change" : "Save"}</button></div>
              : !done && <button className="btn small" onClick={() => send(t.id)}>I have read this</button>}</div></li>); })}</ol>
        {error && <div className="refusal small">{error}</div>}</section>
    </>
  );
}

const STATE: Record<string, [string, string]> = { sent: ["HR is checking", ""], checked: ["Checked by HR", "ok"], sent_back: ["Please change", "warn"] };

function Section({ section, sent, reload, me }: { section: any; sent?: any; reload: () => void; me: string }) {
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState<Record<string, string>>({});
  const [file, setFile] = useState<any>(null);
  const [error, setError] = useState("");
  const start = () => { setForm(Object.fromEntries(section.fields.filter((f: any) => f.kind !== "file").map((f: any) => [f.id, sent?.answers[f.id] || ""]))); setFile(null); setError(""); setOpen(true); };
  const send = async (body: any) => { try { await api.post(`/api/joiners/me/sections/${section.id}`, body); setOpen(false); reload(); } catch (e: any) { setError(e.message); } };
  const set = (id: string, v: string) => setForm({ ...form, [id]: v });
  return <div className="joiner-section"><div className="row"><div><b>{section.title}</b><div className="small muted">{section.why}</div></div><span className="spacer" />{sent && <span className={`tag ${STATE[sent.state][1]}`}>{STATE[sent.state][0]}</span>}{!open && <button className="btn small" onClick={start}>{sent ? "Change" : "Fill in"}</button>}</div>
    {sent?.state === "sent_back" && <div className="refusal small">{sent.checked_by}: {sent.note}</div>}
    {sent && !open && <Answers section={section} sent={sent} person={me} />}
    {open && <div className="stack time-fix joiner-fields">{section.fields.map((f: any) => <label key={f.id}>{f.label}
      {f.kind === "choice" ? <select value={form[f.id]} onChange={(e) => set(f.id, e.target.value)}><option value="">Choose</option>{f.options.map((o: string) => <option key={o}>{o}</option>)}</select>
        : f.kind === "file" ? <input type="file" accept="image/png,image/jpeg,application/pdf" onChange={async (e) => setFile(e.target.files?.[0] ? await readFile(e.target.files[0]) : null)} />
        : <input value={form[f.id]} maxLength={120} inputMode={f.kind === "text" ? "text" : "numeric"} onChange={(e) => set(f.id, e.target.value)} />}</label>)}
      {error && <div className="refusal small">{error}</div>}
      <div className="row"><button className="btn primary" onClick={() => send({ answers: form, file })}>Send to HR</button>{section.skip && <button className="btn" onClick={() => send({ skip: true })}>{section.skip}</button>}<button className="btn ghost" onClick={() => setOpen(false)}>Cancel</button></div></div>}</div>;
}

function Answers({ section, sent, person }: { section: any; sent: any; person: string }) {
  if (sent.answers.skipped) return <p className="small" style={{ margin: 0 }}>{sent.answers.skipped}.</p>;
  return <dl className="joiner-answers">{section.fields.map((f: any) => <div key={f.id}><dt>{f.label}</dt><dd>{f.kind === "file" ? <a href={`/api/joiners/${person}/document`} target="_blank" rel="noreferrer">{sent.answers[f.id]?.name}</a> : sent.answers[f.id]}</dd></div>)}</dl>;
}

function CheckDetails({ joiner, sections, reload, close }: { joiner: any; sections: any[]; reload: () => void; close: () => void }) {
  const [back, setBack] = useState("");
  const [note, setNote] = useState("");
  const [error, setError] = useState("");
  const send = async (id: string, body: any) => { try { await api.post(`/api/joiners/${joiner.person_id}/sections/${id}`, { ...body, at: joiner.sections[id].at }); setBack(""); setNote(""); setError(""); } catch (e: any) { setError(e.message); } reload(); };
  return <section className="panel panel-pad stack" style={{ marginBottom: 16 }}><div className="row"><h2 style={{ margin: 0 }}>{joiner.name}'s details</h2><span className="spacer" /><button className="btn small ghost" onClick={close}>Close</button></div>
    {error && <div className="refusal small">{error}</div>}
    {sections.map((s) => { const sent = joiner.sections[s.id]; return <div key={s.id} className="joiner-section"><div className="row"><b>{s.title}</b><span className="spacer" />{sent ? <span className={`tag ${STATE[sent.state][1]}`}>{sent.state === "sent" ? "To check" : sent.state === "sent_back" ? "Sent back" : `Checked by ${sent.checked_by}`}</span> : <span className="small muted">Not sent yet</span>}</div>
      {sent && <Answers section={s} sent={sent} person={joiner.person_id} />}{sent?.note && <p className="small muted" style={{ margin: 0 }}>You asked: {sent.note}</p>}
      {sent?.state === "sent" && (back === s.id ? <div className="row time-fix"><input autoFocus aria-label="What needs to change" placeholder="What needs to change" value={note} onChange={(e) => setNote(e.target.value)} style={{ flex: 1 }} /><button className="btn small" disabled={!note.trim()} onClick={() => send(s.id, { right: false, note })}>Send back</button><button className="btn small ghost" onClick={() => setBack("")}>Cancel</button></div>
        : <div className="row"><button className="btn small primary" onClick={() => send(s.id, { right: true })}>Looks right</button><button className="btn small" onClick={() => { setBack(s.id); setNote(""); }}>Send back</button></div>)}</div>; })}</section>;
}

function Office({ data, reload }: { data: any; reload: () => void }) {
  const { go, toast } = useApp();
  const [chosen, setChosen] = useState<string[]>([]);
  const [result, setResult] = useState<any>(null);
  const [open, setOpen] = useState("");
  const [back, setBack] = useState<any>(null);   // whose offer is being withdrawn
  const [why, setWhy] = useState("");
  const [refused, setRefused] = useState("");
  const withdraw = async () => { try { const r = await api.post<any>(`/api/joiners/${back.person_id}/withdraw`, { reason: why }); toast(r.failed.length ? `${r.withdrawn}'s offer is withdrawn and they can't sign in, but ${r.failed.length} step(s) could not be undone yet. See the top of this page.` : `${r.withdrawn}'s offer is withdrawn. ${r.undone} steps were undone.`); setBack(null); setRefused(""); reload(); } catch (e: any) { setRefused(e.message); } };
  const finishUndo = async (u: any) => { try { const r = await api.post<any>(`/api/joiners/${u.person_id}/finish-undo`); toast(r.failed.length ? "The other system still isn't answering. Try again later." : `Everything for ${u.name} is undone.`); reload(); } catch (e: any) { toast(e.message); } };
  const looking = data.joiners.find((j: any) => j.person_id === open && j.sections);
  const remind = async (j: any) => { try { await api.post(`/api/joiners/${j.person_id}/remind`, {}); toast(`${j.name} will see your reminder.`); reload(); } catch (e: any) { toast(e.message); } };
  const ready = data.joiners.filter((j: any) => !j.blocked).map((j: any) => j.person_id);
  const start = async () => { try { const r = await api.post<any>("/api/joiners/start", { people: chosen }); setResult(r); setChosen([]); reload(); } catch (e: any) { toast(e.message); } };
  return (
    <>
      <div className="page-head"><h1>{say("New joiners")}</h1><p>People who said yes and have not started yet. Starting onboarding orders the laptop, access card, accounts and payroll set-up for each of them.</p></div>
      {result && <div className={result.left_out.length ? "refusal" : "notice"} style={{ marginBottom: 16 }}>{result.started.length > 0 && `Started for ${result.started.join(", ")}. `}{result.left_out.map((x: any) => `${x.name}: ${x.why}. `)}</div>}
      {data.unfinished.map((u: any) => <div key={u.person_id} className="refusal stack" style={{ marginBottom: 16, gap: 8 }}>
        <span><b>{u.name}'s withdrawal isn't finished.</b> Another system was down, so this is still in place: {u.left.join(", ")}. {u.name} can't sign in.</span>
        <div><button className="btn small" onClick={() => finishUndo(u)}>Try again</button></div></div>)}
      {looking && <CheckDetails joiner={looking} sections={data.sections} reload={reload} close={() => setOpen("")} />}
      {back && <section className="panel panel-pad stack" style={{ marginBottom: 16 }}><h2 style={{ margin: 0 }}>Withdraw {back.name}'s offer?</h2>
        <p style={{ margin: 0 }}>The onboarding is undone: the laptop goes back, the access card is cancelled, payroll is closed and the email account is suspended, so {back.name} can't sign in. This can't be reversed here. HiRa doesn't write to them, so call them first.</p>
        <div className="time-fix"><label>Why<input autoFocus value={why} maxLength={200} onChange={(e) => setWhy(e.target.value)} /></label></div>{refused && <div className="refusal small">{refused}</div>}
        <div className="row"><button className="btn seal" onClick={withdraw}>Withdraw the offer</button><button className="btn" onClick={() => setBack(null)}>Keep the offer</button></div></section>}
      {!data.joiners.length ? <div className="empty">{data.can_start ? "Nobody is waiting to join." : "Nobody is joining your team soon."}</div> : <section className="panel">
        {data.can_start && <div className="panel-pad row"><button className="btn ghost" disabled={!ready.length} onClick={() => setChosen(chosen.length ? [] : ready.slice(0, data.most))}>{chosen.length ? "Clear" : `Choose everyone who is ready (${Math.min(ready.length, data.most)})`}</button><span className="spacer" />
          <button className="btn primary" disabled={!chosen.length} onClick={start}>{chosen.length ? `Start onboarding for ${chosen.length}` : "Start onboarding"}</button></div>}
        <div style={{ overflowX: "auto" }}><table className="t"><thead><tr>{data.can_start && <th />}<th>Person</th><th>Joins</th><th>Onboarding</th><th>Their own list</th><th>Hello</th></tr></thead><tbody>{data.joiners.map((j: any) => (
          <tr key={j.person_id}>{data.can_start && <td><input type="checkbox" aria-label={`Choose ${j.name}`} disabled={!!j.blocked} checked={chosen.includes(j.person_id)} onChange={(e) => setChosen(e.target.checked ? [...chosen, j.person_id] : chosen.filter((c) => c !== j.person_id))} /></td>}
            <td><b>{j.name}</b><div className="small muted">{j.role}</div></td><td>{inDays(j.days)}<div className="small muted">{nice(j.joins)}</div></td>
            <td>{j.run_id ? <button className="btn small ghost" onClick={() => go(`runs/${j.run_id}`)}>{j.done} of {j.steps} steps done</button> : <span className="small muted">{j.blocked ? j.blocked : "Not started"}</span>}{j.with_people > 0 && <span className="tag rule">{j.with_people} with a person</span>}</td>
            <td>{j.left ? `${j.left} left to do` : "Finished"}{data.can_start && <div className="row"><button className="btn small ghost" onClick={() => setOpen(j.person_id)}>Details{Object.values(j.sections).some((s: any) => s.state === "sent") && <span className="tag warn">To check</span>}</button>{j.left > 0 && <button className="btn small ghost" onClick={() => remind(j)}>Remind</button>}{data.can_withdraw && <button className="btn small ghost" onClick={() => { setBack(j); setWhy(""); setRefused(""); window.scrollTo(0, 0); }}>Withdraw offer</button>}</div>}{j.answers.shirt && <div className="small muted">T-shirt {j.answers.shirt}</div>}</td><td className="small">{j.answers.hello}</td></tr>))}</tbody></table></div></section>}
    </>
  );
}
