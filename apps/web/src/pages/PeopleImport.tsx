import { t as say } from "../languages";
import { useEffect, useState } from "react";
import { api } from "../api";
import { useApp } from "../context";

const ACTION: Record<string, string> = { create: "New", update: "Update", unchanged: "No change", error: "Has errors" };

export default function PeopleImport({ arg: _arg }: { arg: string | null }) {
  const { toast, go } = useApp();
  const [template, setTemplate] = useState<any>(null);
  const [csv, setCsv] = useState<string>("");
  const [fileName, setFileName] = useState<string>("");
  const [mapping, setMapping] = useState<Record<string, string | null> | null>(null);
  const [report, setReport] = useState<any>(null);
  const [result, setResult] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const [key, setKey] = useState<string>("");

  useEffect(() => { api.get("/api/org/import/template").then(setTemplate).catch(() => {}); }, []);

  const check = (text: string, map: Record<string, string | null> | null) => {
    setBusy(true);
    setResult(null);
    api.post("/api/org/import/check", { csv: text, mapping: map })
      .then((r) => { setReport(r); setMapping(r.mapping); setKey(`org-import:${r.file_sha256.slice(0, 16)}:${Date.now()}`); })
      .catch((e) => toast(e.message)).finally(() => setBusy(false));
  };

  const load = (text: string, name: string) => { setCsv(text); setFileName(name); setMapping(null); check(text, null); };

  const onFile = (e: any) => {
    const f: File | undefined = e.target.files?.[0];
    if (!f) return;
    if (!/\.csv$/i.test(f.name)) { toast("Please save the sheet as CSV first (Excel: File → Save As → CSV UTF-8)."); return; }
    f.text().then((t) => load(t, f.name));
  };

  const download = () => {
    const blob = new Blob([template.csv], { type: "text/csv" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = template.filename;
    a.click();
  };

  const doImport = () => {
    setBusy(true);
    api.post("/api/org/import/apply", { csv, mapping, idempotency_key: key })
      .then((r) => { setResult(r); toast(r.summary_text); })
      .catch((e) => toast(e.message)).finally(() => setBusy(false));
  };

  const s = report?.summary;
  return (
    <>
      <div className="page-head">
        <h1>{say("Import people")}</h1>
        <p>Load or update employees from a spreadsheet. You see exactly what will change before anything is saved.</p>
      </div>
      <div className="stack">
        <section className="panel panel-pad stack">
          <h2>1. Choose a file</h2>
          <div className="row" style={{ flexWrap: "wrap" }}>
            <input type="file" accept=".csv,text/csv" onChange={onFile} />
            {template && <button className="btn" onClick={download}>Download the template</button>}
            {template && <button className="btn" onClick={() => load(template.csv, "sample (10 people)")}>Try the sample</button>}
          </div>
          <p className="small muted">{template?.formats || "CSV only."} Personal identifiers such as PAN or bank details are never imported here; they are collected during onboarding.</p>
          {fileName && <div className="small">File: <b>{fileName}</b></div>}
        </section>

        {report && (
          <section className="panel panel-pad stack">
            <h2>2. Match the columns</h2>
            <div className="kv">
              {report.columns.map((c: any) => (
                <span key={c.key} style={{ display: "contents" }}>
                  <div className="k">{c.label}{c.required ? " *" : ""}</div>
                  <div>
                    <select value={mapping?.[c.key] || ""} onChange={(e) => setMapping({ ...(mapping || {}), [c.key]: e.target.value || null })}>
                      <option value="">— not in my file —</option>
                      {report.headers.map((h: string) => <option key={h} value={h}>{h}</option>)}
                    </select>
                    {c.hint && <span className="small muted"> {c.hint}</span>}
                  </div>
                </span>
              ))}
            </div>
            {report.ignored_columns.length > 0 && (
              <div className="small">{report.ignored_columns.map((c: any) => <div key={c.column}><span className="tag">Skipped</span> {c.column}: {c.reason}</div>)}</div>
            )}
            <div><button className="btn" disabled={busy} onClick={() => check(csv, mapping)}>Check again with this matching</button></div>
          </section>
        )}

        {report && (
          <section className="panel panel-pad stack">
            <h2>3. Check (nothing saved yet)</h2>
            <div className={report.errors.length ? "refusal" : "notice"}>
              <b>{s.create} to create, {s.update} to update, {s.unchanged} unchanged, {s.errors} error{s.errors === 1 ? "" : "s"}</b>
              {report.errors.length > 0 && <div className="small">Fix these in your file and choose it again. One error stops the whole import, so nothing is half-loaded.</div>}
            </div>
            {report.errors.length > 0 && (
              <table className="t small"><thead><tr><th>Row</th><th>Column</th><th>Problem</th></tr></thead><tbody>
                {report.errors.map((e: any, i: number) => <tr key={i}><td>{e.row ?? "—"}</td><td>{e.column || "—"}</td><td>{e.message}</td></tr>)}
              </tbody></table>
            )}
            {report.warnings.length > 0 && (
              <div className="small">{report.warnings.map((w: any, i: number) => <div key={i}><span className="tag warn">Row {w.row}</span> {w.message}</div>)}</div>
            )}
            <table className="t small"><thead><tr><th>Row</th><th>Person</th><th>What happens</th></tr></thead><tbody>
              {report.rows.map((r: any) => (
                <tr key={r.row}>
                  <td>{r.row}</td><td>{r.full_name || "—"}</td>
                  <td>{ACTION[r.action] || r.action}{r.changes?.length ? `: ${r.changes.map((c: any) => `${c.field} ${c.from ?? "—"} → ${c.to ?? "—"}`).join("; ")}` : ""}</td>
                </tr>
              ))}
            </tbody></table>
          </section>
        )}

        {report && !report.errors.length && (
          <section className="panel panel-pad stack">
            <h2>4. Import</h2>
            {result ? (
              <div className="notice">
                <b>{result.summary_text}.</b> {result.replayed ? "This import had already been done; nothing was repeated." : "Recorded in the history log."}
                <div className="row" style={{ marginTop: 8 }}><button className="btn" onClick={() => go("org-chart")}>See the org chart</button></div>
              </div>
            ) : s.create + s.update === 0 ? <p className="small muted">Everything in this file already matches the records. Nothing to import.</p> : (
              <div><button className="btn primary" disabled={busy} onClick={doImport}>Import {s.create + s.update} {s.create + s.update === 1 ? "person" : "people"}</button></div>
            )}
          </section>
        )}
        {!report && <section className="panel panel-pad"><p className="empty">Choose a CSV file, or try the sample, to see the check.</p></section>}
      </div>
    </>
  );
}
