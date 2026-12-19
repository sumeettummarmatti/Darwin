import { useState } from "react";
import { Paperclip } from "lucide-react";
import { api } from "../api";
import { readFile } from "../files";
import { usePoll } from "../hooks";

// Tax proofs: send the paper behind an amount you declared, and, for HR operations, the papers waiting to be checked.
const newKey = () => `tp-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
const inr = (n: number) => `₹${Math.round(n).toLocaleString("en-IN")}`;
const STATE: Record<string, [string, string]> = { waiting: ["Being checked", "warn"], accepted: ["Accepted", "ok"], turned_down: ["Turned down, send it again", "seal"] };

export default function TaxProofs({ go }: { go: (page: string) => void }) {
  const [data, reload, failed] = usePoll<any>("/api/payroll/proofs", 8000);
  const [form, setForm] = useState({ kind: "savings", amount: "" });
  const [file, setFile] = useState<File>();
  const [key, setKey] = useState(newKey);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  if (failed) return <div className="refusal">{failed}</div>;
  if (!data) return <div className="empty">Loading proofs…</div>;
  const send = async () => {
    setBusy(true);
    try { await api.post("/api/payroll/proofs", { ...form, file: file && await readFile(file), idempotency_key: key }); setForm({ ...form, amount: "" }); setFile(undefined); setKey(newKey()); setError(""); reload(); } catch (e: any) { setError(e.message); }
    setBusy(false);
  };
  const row = (p: any, name: boolean) => <div key={p.id} className="row award-row"><div><b>{name ? `${p.name}: ${p.label.toLowerCase()}` : p.label}</b> <span className="amt">{inr(p.amount)}</span><div className="small muted">{p.id}, {p.tax_year}–{String(p.tax_year + 1).slice(2)}. <a href={`/api/payroll/proofs/${p.id}/file`}><Paperclip size={13} /> {p.file_name}</a></div></div><span className="spacer" />{!name && <span className={`tag ${STATE[p.state][1]}`}>{STATE[p.state][0]}</span>}</div>;
  return <>
    <section className="panel panel-pad stack time-fix"><div><h2 style={{ margin: 0 }}>Your proofs</h2><p className="small muted" style={{ margin: "4px 0 0" }}>{data.proofs_needed ? "Proofs are due. Under the old rules, only accepted amounts lower your tax until March." : "Until December your declared amounts count. From January to March, only amounts with an accepted proof do."}</p></div>
      <div className="hours-dates"><label>What it proves<select value={form.kind} onChange={(e) => setForm({ ...form, kind: e.target.value })}>{Object.entries(data.kinds).map(([id, l]) => <option key={id} value={id}>{l as string}</option>)}</select></label>
        <label>Amount for the year<input type="number" min="1" value={form.amount} onChange={(e) => setForm({ ...form, amount: e.target.value })} /></label></div>
      <label>Paper: a picture or a PDF, under 1.5 MB<input key={key} type="file" accept="image/png,image/jpeg,application/pdf" onChange={(e) => setFile(e.target.files?.[0])} /></label>
      {error && <div className="refusal small">{error}</div>}<div><button className="btn primary" disabled={busy || !file || !form.amount} onClick={send}>Send the proof</button></div>
      {data.mine.map((p: any) => row(p, false))}</section>
    {data.to_check.length > 0 && <section className="panel panel-pad"><div className="row"><h2 style={{ margin: 0 }}>Proofs to check</h2><span className="spacer" /><button className="btn small" onClick={() => go("inbox")}>Decide in Approvals</button></div><p className="small muted">Open each paper and compare the amount.</p>{data.to_check.map((p: any) => row(p, true))}</section>}
  </>;
}
