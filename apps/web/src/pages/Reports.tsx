import { t as say } from "../languages";
import { useEffect, useState } from "react";
import { Bookmark, Download, Play, Sparkles, Trash2 } from "lucide-react";
import { api, fmtInr } from "../api";
import { useApp } from "../context";
import { usePoll } from "../hooks";

// Reports: standard reports computed from the data. Pick a report and filters (or ask in plain English:
// the AI only proposes the report and filters, code checks them, you press Run). Every number opens to
// the rows behind it; every table downloads as CSV. Small groups show "too few to show".

type Spec = { report: string; group_by: string | null; filters: Record<string, any> };
type Col = [string, string];
const DIM_WORDS: Record<string, string> = { department: "Department", location: "Location", grade: "Grade" };
const input = { border: "1px solid var(--line)", borderRadius: "var(--r-sm)", padding: "6px 8px", background: "var(--surface)" };
const TOO_FEW = "too few to show";

export default function Reports() {
  const { user } = useApp();
  const [cat, reloadCat, error] = usePoll<any>("/api/reports", 0);
  const [spec, setSpec] = useState<Spec>({ report: "headcount", group_by: "department", filters: {} });
  const [result, setResult] = useState<any>(null);
  const [drill, setDrill] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function run(s: Spec = spec) {
    setBusy(true); setErr(null); setDrill(null);
    try { setResult(await api.post("/api/reports/run", { spec: s })); } catch (e: any) { setErr(e.message); setResult(null); }
    finally { setBusy(false); }
  }
  useEffect(() => { if (cat) run(); }, [!!cat, user.id]); // eslint-disable-line react-hooks/exhaustive-deps

  if (error) return <div className="refusal">{error}</div>;
  if (!cat) return <div className="empty">Loading reports…</div>;
  const allowed = cat.allowed;

  async function open(group: string | null) {
    setErr(null);
    try { setDrill(await api.post("/api/reports/drill", { spec: result.spec, group })); } catch (e: any) { setErr(e.message); }
  }

  return (
    <>
      <div className="page-head">
        <h1>{say("Reports")}</h1>
        <p>Every number is worked out from the HR record and the process history when you press Run, and opens to the rows behind it.
          {cat.scope.includes("*") ? "" : ` You see your own departments only (${cat.scope.join(", ")}).`}
          {cat.access.sees_names ? "" : " Names are hidden for your role."}</p>
      </div>

      <Ask allowed={allowed} onUse={(s) => { setSpec(s); run(s); }} />

      <div className="split" style={{ alignItems: "flex-start", marginTop: 16 }}>
        <section className="panel panel-pad stack" style={{ gap: 12 }}>
          <h2 style={{ margin: 0 }}>Build a report</h2>
          <Builder allowed={allowed} spec={spec} setSpec={setSpec} />
          <div className="row" style={{ gap: 8 }}>
            <button className="btn primary" disabled={busy} onClick={() => run()}><Play size={14} /> Run</button>
            <SaveButton spec={result?.spec} onSaved={reloadCat} />
          </div>
        </section>
        <Saved saved={cat.saved} allowed={allowed} onOpen={(s) => { setSpec(s); run(s); }} onChange={reloadCat} />
      </div>

      {err && <div className="refusal" style={{ marginTop: 12 }}>{err}</div>}
      {result && <Result result={result} onOpen={open} />}
      {drill && <Drill drill={drill} onClose={() => setDrill(null)} />}
    </>
  );
}

// ── plain-English question → checked spec ───────────────────────────────────

function Ask({ allowed, onUse }: { allowed: any; onUse: (s: Spec) => void }) {
  const [q, setQ] = useState("");
  const [out, setOut] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  async function ask() {
    setBusy(true); setErr(null); setOut(null);
    try { setOut(await api.post("/api/reports/ask", { question: q })); } catch (e: any) { setErr(e.message); }
    finally { setBusy(false); }
  }
  return (
    <section className="panel panel-pad stack" style={{ gap: 10 }}>
      <h2 style={{ margin: 0 }}><Sparkles size={16} /> Ask a question</h2>
      <div className="row" style={{ gap: 8 }}>
        <input style={{ ...input, flex: 1 }} value={q} placeholder="For example: attrition by grade last year, or leave taken in Engineering"
          onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => e.key === "Enter" && q.trim() && ask()} />
        <button className="btn" disabled={busy || !q.trim()} onClick={ask}>{busy ? "Reading…" : "Ask"}</button>
      </div>
      <p className="small muted" style={{ margin: 0 }}>The AI never sees employee data and never writes database queries. It only picks a report and filters from the list below; the platform checks its pick before you run it.</p>
      {err && <div className="refusal">{err}</div>}
      {out && (out.accepted ? (
        <div className="notice stack" style={{ gap: 6 }}>
          <b>Here is what I understood. Check it, then run it.</b>
          <SpecWords spec={out.spec} allowed={allowed} />
          {out.confidence !== null && out.confidence < 0.5 && <span className="small">The AI wasn't sure about this one. Adjust the filters below if it's not what you meant.</span>}
          <div className="row small muted" style={{ gap: 12 }}>
            <span>Checked against the allowed reports and filters</span><span>Cost {fmtInr(out.cost_inr)}</span>
          </div>
          <div><button className="btn primary small" onClick={() => onUse(out.spec)}><Play size={13} /> Run this report</button></div>
        </div>
      ) : (
        <div className="refusal stack" style={{ gap: 4 }}>
          <b>I couldn't turn that into an allowed report, so nothing was run.</b>
          {(out.problems || []).map((p: string) => <span key={p} className="small">{p}</span>)}
        </div>
      ))}
    </section>
  );
}

function SpecWords({ spec, allowed }: { spec: Spec; allowed: any }) {
  const f = spec.filters || {};
  const label = (dim: string, v: string) => allowed.labels?.[dim]?.[v] || v;
  const parts = ["department", "location", "grade"].filter((d) => (f[d] || []).length)
    .map((d) => `${DIM_WORDS[d]}: ${f[d].map((v: string) => label(d, v)).join(", ")}`);
  if (f.date_to && spec.report === "headcount") parts.push(`As it was on ${f.date_to}`);
  else if (f.date_from || f.date_to) parts.push(`From ${f.date_from || "the start"} to ${f.date_to || "today"}`);
  return (
    <div className="stack" style={{ gap: 2 }}>
      <span><b>{allowed.reports[spec.report]?.title}</b>{spec.group_by ? ` by ${DIM_WORDS[spec.group_by].toLowerCase()}` : ""}</span>
      <span className="small">{parts.length ? parts.join(" · ") : "No filters: everyone you can see, last twelve months"}</span>
    </div>
  );
}

// ── filter builder ───────────────────────────────────────────────────────────

function Builder({ allowed, spec, setSpec }: { allowed: any; spec: Spec; setSpec: (s: Spec) => void }) {
  const entry = allowed.reports[spec.report];
  const set = (patch: Partial<Spec>) => setSpec({ ...spec, ...patch });
  const setFilter = (k: string, v: any) => set({ filters: { ...spec.filters, [k]: v } });
  const toggle = (dim: string, v: string) => {
    const cur: string[] = spec.filters[dim] || [];
    setFilter(dim, cur.includes(v) ? cur.filter((x) => x !== v) : [...cur, v]);
  };
  return (
    <div className="stack" style={{ gap: 10 }}>
      <label className="stack small" style={{ gap: 4 }}>Report
        <select style={input} value={spec.report} onChange={(e) => {
          const next = allowed.reports[e.target.value];
          setSpec({ report: e.target.value, group_by: next.dimensions[0] || null, filters: {} });
        }}>
          {Object.entries(allowed.reports).map(([id, r]: any) => <option key={id} value={id}>{r.title}</option>)}
        </select>
      </label>
      {entry.dimensions.length > 0 && (
        <div className="row small" style={{ gap: 6, flexWrap: "wrap" }}>
          <span>Group by</span>
          {entry.dimensions.map((d: string) => (
            <button key={d} className={`btn small ${spec.group_by === d ? "primary" : ""}`} onClick={() => set({ group_by: d })}>{DIM_WORDS[d]}</button>
          ))}
        </div>
      )}
      {["department", "location", "grade"].filter((d) => entry.filters.includes(d)).map((d) => (
        <div key={d} className="row small" style={{ gap: 6, flexWrap: "wrap" }}>
          <span style={{ minWidth: 80 }}>{DIM_WORDS[d]}</span>
          {(allowed.values[d] || []).map((v: string) => (
            <button key={v} className={`btn small ${(spec.filters[d] || []).includes(v) ? "primary" : "ghost"}`} onClick={() => toggle(d, v)}>
              {allowed.labels[d][v]}
            </button>
          ))}
          {!(spec.filters[d] || []).length && <span className="muted">all</span>}
        </div>
      ))}
      {entry.filters.includes("date_to") && !entry.filters.includes("date_from") && (
        <label className="row small" style={{ gap: 8 }}>As it was on <input type="date" style={input} value={spec.filters.date_to || ""} onChange={(e) => setFilter("date_to", e.target.value)} />{!spec.filters.date_to && <span className="muted">today</span>}</label>
      )}
      {entry.filters.includes("date_from") && (
        <div className="row small" style={{ gap: 6 }}>
          <span style={{ minWidth: 80 }}>Dates</span>
          <input type="date" style={input} value={spec.filters.date_from || ""} onChange={(e) => setFilter("date_from", e.target.value)} />
          <span>to</span>
          <input type="date" style={input} value={spec.filters.date_to || ""} onChange={(e) => setFilter("date_to", e.target.value)} />
          {!spec.filters.date_from && <span className="muted">last twelve months</span>}
        </div>
      )}
      {entry.filters.length === 0 && <span className="small muted">This report covers everything you can see; it has no filters.</span>}
    </div>
  );
}

// ── saved reports ────────────────────────────────────────────────────────────

function SaveButton({ spec, onSaved }: { spec?: Spec; onSaved: () => void }) {
  const [name, setName] = useState("");
  const [open, setOpen] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  if (!spec) return null;
  if (!open) return <button className="btn" onClick={() => setOpen(true)}><Bookmark size={14} /> Save this report</button>;
  async function save() {
    try { await api.post("/api/reports/saved", { name, spec }); setOpen(false); setName(""); onSaved(); } catch (e: any) { setErr(e.message); }
  }
  return (
    <span className="row" style={{ gap: 6 }}>
      <input style={input} autoFocus placeholder="Name it" value={name} onChange={(e) => setName(e.target.value)} onKeyDown={(e) => e.key === "Enter" && save()} />
      <button className="btn small primary" onClick={save}>Save</button>
      {err && <span className="small" style={{ color: "var(--seal)" }}>{err}</span>}
    </span>
  );
}

function Saved({ saved, allowed, onOpen, onChange }: { saved: any[]; allowed: any; onOpen: (s: Spec) => void; onChange: () => void }) {
  return (
    <section className="panel panel-pad stack" style={{ gap: 8 }}>
      <h2 style={{ margin: 0 }}>My saved reports</h2>
      {!saved.length && <p className="small muted" style={{ margin: 0 }}>Nothing saved yet. Run a report, then press "Save this report" to keep it here. Only you see your list.</p>}
      {saved.map((s) => (
        <div key={s.id} className="row" style={{ gap: 8 }}>
          <button className="metric-btn" style={{ textAlign: "left", flex: 1 }} onClick={() => onOpen(s.spec)}>
            <b>{s.name}</b><div className="small muted">{allowed.reports[s.spec.report]?.title}</div>
          </button>
          <button className="btn small ghost" title="Remove" onClick={() => api.post(`/api/reports/saved/${s.id}/delete`).then(onChange)}><Trash2 size={13} /></button>
        </div>
      ))}
    </section>
  );
}

// ── results ──────────────────────────────────────────────────────────────────

const csvHref = (path: string, spec: Spec, group?: string | null) =>
  `${path}?spec=${encodeURIComponent(JSON.stringify(spec))}${group != null ? `&group=${encodeURIComponent(group)}` : ""}`;

function show(key: string, v: any) {
  if (v === null || v === undefined) return "—";
  if (v === TOO_FEW) return <span className="tag">too few to show</span>;
  if (key.endsWith("_inr")) return fmtInr(v);
  if (key.endsWith("_pct")) return `${v}%`;
  return String(v);
}

function Result({ result, onOpen }: { result: any; onOpen: (g: string | null) => void }) {
  const cols: Col[] = result.columns;
  const chartKey: string = result.chart;
  const max = Math.max(1, ...result.rows.map((r: any) => (typeof r[chartKey] === "number" ? r[chartKey] : 0)));
  const fnf = result.headline;
  return (
    <section className="panel" style={{ marginTop: 16 }}>
      <div className="panel-pad row" style={{ gap: 8 }}>
        <div className="stack" style={{ gap: 2 }}>
          <h2 style={{ margin: 0 }}>{result.title}{result.spec.group_by ? ` by ${DIM_WORDS[result.spec.group_by].toLowerCase()}` : ""}</h2>
          <span className="small muted">{result.note} Rules: {result.policy}{result.k_min ? `, groups under ${result.k_min} people hidden where needed` : ""}.</span>
          {fnf && <span className="small"><b>{fnf.on_time_pct === null ? "No F&F signed yet" : `${fnf.on_time_pct}% of ${fnf.signed} signed settlements were on time`}</b> (target {fnf.target_days} days after the last day).</span>}
        </div>
        <span className="spacer" />
        <a className="btn small" href={csvHref("/api/reports/export.csv", result.spec)}><Download size={13} /> CSV</a>
        <button className="btn small" onClick={() => onOpen(null)}>Show all rows</button>
      </div>
      <table className="t">
        <thead><tr>{cols.map(([k, t]) => <th key={k}>{t}</th>)}<th style={{ width: "28%" }}></th></tr></thead>
        <tbody>
          {result.rows.map((r: any) => (
            <tr key={String(r.group)} className={r.suppressed ? "" : "click"} onClick={() => !r.suppressed && onOpen(String(r.group))}
              title={r.suppressed ? "Too few people to show who they are" : "Open the rows behind this number"}>
              {cols.map(([k]) => <td key={k}>{k === "label" ? <><b>{r.label}</b>{r.about && <div className="small muted">{r.about}</div>}</> : show(k, r[k])}</td>)}
              <td>{typeof r[chartKey] === "number" && <div className="bar"><span style={{ width: `${(100 * r[chartKey]) / max}%`, background: "var(--agent)" }} /></div>}</td>
            </tr>
          ))}
          {!result.rows.length && <tr><td colSpan={cols.length + 1} className="empty">Nothing to show for these filters yet. Try a wider date range or fewer filters.</td></tr>}
          {result.total && result.rows.length > 0 && (
            <tr>{cols.map(([k]) => <td key={k}><b>{k === "label" ? result.total.label : show(k, result.total[k])}</b></td>)}<td /></tr>
          )}
        </tbody>
      </table>
    </section>
  );
}

function Drill({ drill, onClose }: { drill: any; onClose: () => void }) {
  const cols: Col[] = drill.columns;
  return (
    <section className="panel" style={{ marginTop: 16 }}>
      <div className="panel-pad row" style={{ gap: 8 }}>
        <div className="stack" style={{ gap: 2 }}>
          <h2 style={{ margin: 0 }}>Behind the number: {drill.title} · {drill.group_label}</h2>
          <span className="small muted">{drill.rows.length} row{drill.rows.length === 1 ? "" : "s"}{drill.names_hidden ? ". Names are hidden for your role." : "."}</span>
        </div>
        <span className="spacer" />
        <a className="btn small" href={csvHref("/api/reports/drill.csv", drill.spec, drill.group)}><Download size={13} /> CSV</a>
        <button className="btn small ghost" onClick={onClose}>Close</button>
      </div>
      <table className="t">
        <thead><tr>{cols.map(([k, t]) => <th key={k}>{t}</th>)}</tr></thead>
        <tbody>
          {drill.rows.map((r: any, i: number) => <tr key={i}>{cols.map(([k]) => <td key={k}>{show(k, r[k])}</td>)}</tr>)}
          {!drill.rows.length && <tr><td colSpan={cols.length} className="empty">No rows behind this number.</td></tr>}
        </tbody>
      </table>
    </section>
  );
}
