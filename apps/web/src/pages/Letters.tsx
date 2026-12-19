import { t as say } from "../languages";
import { useState } from "react";
import { Printer } from "lucide-react";
import { api } from "../api";
import { usePoll } from "../hooks";

// HR letters: made from the record with fixed wording, ready to print. The code at the foot proves a letter is real.
const nice = (d: string) => new Date(`${d}T00:00:00`).toLocaleDateString("en-IN", { day: "numeric", month: "long", year: "numeric" });

export default function Letters() {
  const [data, reload, loadError] = usePoll<any>("/api/letters", 0);
  const [at, setAt] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [code, setCode] = useState("");
  const [found, setFound] = useState("");
  if (loadError) return <div className="refusal">{loadError}</div>;
  if (!data) return <div className="empty">Loading your letters…</div>;
  const open = data.mine.find((m: any) => m.code === at) || data.mine[0];
  const make = async (id: string) => { try { const r = await api.post<any>(`/api/letters/${id}`, {}); setAt(r.mine.find((m: any) => m.letter === id).code); setError(""); reload(); } catch (e: any) { setError(e.message); } };
  const check = async () => { try { const r = await api.get<any>(`/api/letters/check/${encodeURIComponent(code.trim())}`); setFound(`Yes, we issued this: ${r.label}, on ${nice(r.day)}. Its fingerprint should read ${r.fingerprint}.`); } catch (e: any) { setFound(e.message); } };
  return (
    <>
      <div className="page-head"><h1>{say("Letters")}</h1><p>Make a letter for a bank, a landlord or a visa, straight from your record. No waiting and no AI: the wording is fixed by HR.</p></div>
      {error && <div className="refusal no-print" style={{ marginBottom: 16 }}>{error}</div>}
      <div className="split ticket-split"><div className="stack no-print">
        <div className="panel ticket-list">{data.letters.map((l: any) => <button key={l.id} onClick={() => make(l.id)}><b>{l.label}</b><span className="small muted">{l.for}</span></button>)}</div>
        {data.mine.length > 1 && <div className="panel ticket-list">{data.mine.map((m: any) => <button key={m.code} className={m === open ? "active" : ""} onClick={() => setAt(m.code)}><span>{m.label}</span><span className="small muted">{nice(m.day)}</span></button>)}</div>}
        <div className="panel panel-pad stack time-fix"><label>Check a letter for a bank or an embassy that asks<input placeholder="Code at the foot of the letter" value={code} onChange={(e) => setCode(e.target.value)} /></label><div><button className="btn small" disabled={!code.trim()} onClick={check}>Check it</button></div>{found && <p className="small" role="status" style={{ margin: 0 }}>{found}</p>}</div></div>
        {open ? <section className="panel letter"><div className="row no-print"><span className="spacer" /><button className="btn small" onClick={() => window.print()}><Printer size={14} /> Print or save as PDF</button></div>
          <p>{nice(open.day)}</p><h2>{open.label}</h2><p>To whom it may concern,</p><p>{open.text}</p><p>This letter was issued at the employee's request.</p><p>Human Resources</p>
          <footer className="small muted">Code {open.code}. Fingerprint {open.fingerprint}. Synthetic demo letter.</footer></section> : <div className="empty">Choose a letter to see it here.</div>}</div>
    </>
  );
}
