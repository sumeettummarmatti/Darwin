import { t as say } from "../languages";
import { useEffect, useState } from "react";
import { api } from "../api";
import { useApp } from "../context";
import { usePoll } from "../hooks";
import { plainAction } from "../components/Pretty";

type Step = { role: string; approver?: string; level?: number; title?: string; user?: string; label?: string; skip_if_amount_under?: number | null };
type Chain = { action: string; label?: string; steps: Step[] };
type Rule = { id: string; label: string; match: Record<string, any>; chain: string };
type Draft = { rules: Rule[]; chains: Record<string, Chain> };

const ROLE: Record<string, string> = {
  reporting_manager: "Manager", hr_business_partner: "HR business partner", dept_head: "Department head",
  finance_controller: "Finance Controller", hr_head: "HR Head", legal: "Legal", hiring_manager: "Hiring manager",
  it_lead: "IT", admin_ops: "Admin", hr_ops: "HR Ops", talent_acquisition_lead: "Talent acquisition lead", dpo: "Data protection officer",
};
const role = (r: string) => ROLE[r] || r.replace(/_/g, " ");
const APPROVER: Record<string, string> = {
  manager: "Manager, levels up", department_head: "Head of their department", hrbp: "Their HR partner",
  role: "Anyone with the role", position: "Whoever holds a position", user: "A named person",
};
const KEYS: { key: string; label: string }[] = [
  { key: "department", label: "Department" }, { key: "entity", label: "Legal entity" }, { key: "branch", label: "Office" },
  { key: "state", label: "State" }, { key: "grade", label: "Grade" },
];

function describeStep(s: Step, users: any[]): string {
  const how = s.approver || "role";
  const who = how === "manager" ? (s.level === 1 ? "Their manager" : `Manager ${s.level} levels up`)
    : how === "department_head" ? "Head of their department"
    : how === "hrbp" ? "Their HR business partner"
    : how === "position" ? `The ${s.title}`
    : how === "user" ? (users.find((u) => u.id === s.user)?.name || "a named person")
    : `Any ${role(s.role)}`;
  return who;
}

export default function ApprovalChains() {
  const { toast } = useApp();
  const [data, reload] = usePoll<any>("/api/approvals", 0);
  const [people] = usePoll<any[]>("/api/approvals/people", 0);
  const [action, setAction] = useState<string>("leave.manager_approve");
  const [draft, setDraft] = useState<Draft | null>(null);
  const [check, setCheck] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { setCheck(null); }, [draft]);

  if (!data) return <div className="empty">Loading the approval chains…</div>;
  const view: Draft = draft || data.draft;
  const opts = data.options;
  const meta = data.actions.find((a: any) => a.action === action) || { action, required_roles: [] };
  const rules = view.rules.filter((r) => r.match.action === action);
  const optionName = (key: string, id: string) => (opts[key] || []).find((o: any) => (o.id || o) === id)?.name || id;

  function edit(fn: (d: Draft) => void) {
    const next: Draft = JSON.parse(JSON.stringify(view));
    fn(next);
    setDraft(next);
  }
  function moveRule(id: string, dir: number) {
    edit((d) => {
      const i = d.rules.findIndex((r) => r.id === id);
      const j = i + dir;
      while (j >= 0 && j < d.rules.length && d.rules[j].match.action !== action) return;
      if (j < 0 || j >= d.rules.length) return;
      [d.rules[i], d.rules[j]] = [d.rules[j], d.rules[i]];
    });
  }
  function addRule() {
    edit((d) => {
      let n = 1;
      const base = action.replace(/[^a-z]+/g, "_");
      while (d.chains[`${base}_${n}`]) n++;
      const chain = `${base}_${n}`;
      d.chains[chain] = { action, label: "New chain", steps: meta.required_roles.map((r: string) => ({ role: r, approver: r === "reporting_manager" ? "manager" : "role", level: r === "reporting_manager" ? 1 : undefined })) };
      if (!d.chains[chain].steps.length) d.chains[chain].steps = [{ role: "reporting_manager", approver: "manager", level: 1 }];
      const first = d.rules.findIndex((r) => r.match.action === action);
      d.rules.splice(first < 0 ? d.rules.length : first, 0, { id: "", label: "New rule", match: { action }, chain });
    });
  }
  async function runCheck() {
    setBusy(true);
    try { setCheck(await api.post("/api/approvals/check", { draft })); } catch (e: any) { setCheck({ ok: false, errors: [e.message] }); }
    finally { setBusy(false); }
  }
  async function makeLive() {
    setBusy(true);
    try {
      const r = await api.post("/api/approvals/activate", { draft });
      if (r.ok) { toast(`Approval chains version ${r.ref.split("@v")[1]} is live. Approvals already waiting keep their approvers.`); setDraft(null); setCheck(null); reload(); }
      else setCheck(r);
    } catch (e: any) { setCheck({ ok: false, errors: [e.message] }); }
    finally { setBusy(false); }
  }

  return (
    <>
      <div className="page-head">
        <h1>{say("Approval chains")}</h1>
        <p>Who approves what, by department, legal entity, office, state, grade and amount. The approvers the approval rules require are the minimum: a chain can name people and add steps, never remove one. Nobody approves their own request.</p>
      </div>
      <div className="split" style={{ alignItems: "flex-start" }}>
        <section className="panel">
          <table className="t"><tbody>
            {data.actions.filter((a: any) => a.label || view.rules.some((r) => r.match.action === a.action)).map((a: any) => (
              <tr key={a.action} className={`click ${a.action === action ? "sel" : ""}`} onClick={() => setAction(a.action)}>
                <td><b>{a.label || plainAction(a.action)}</b>
                  <div className="small muted">{view.rules.filter((r) => r.match.action === a.action).length} {view.rules.filter((r) => r.match.action === a.action).length === 1 ? "rule" : "rules"}{a.required_roles.length ? ` · at least ${a.required_roles.map(role).join(a.mode === "sequential" ? " then " : " or ")}` : ""}</div></td>
              </tr>
            ))}
          </tbody></table>
          <div className="panel-pad small muted">Other approvals follow the approval rules as they are: any holder of the required role.</div>
        </section>

        <div className="stack">
          <section className="panel panel-pad stack">
            <div className="row">
              <h2 style={{ margin: 0 }}>{meta.label || plainAction(action)}</h2>
              <span className="small muted">version {data.version}</span>
              <span className="spacer" />
              {!draft && <button className="btn primary" onClick={() => setDraft(JSON.parse(JSON.stringify(data.draft)))}>Change the chains</button>}
              {draft && <>
                <button className="btn ghost" onClick={() => { setDraft(null); setCheck(null); }}>Cancel</button>
                <button className="btn" disabled={busy} onClick={runCheck}>Check this change</button>
                <button className="btn primary" disabled={busy || !check?.ok} title={check?.ok ? "" : "Check the change first"} onClick={makeLive}>Make it live</button>
              </>}
            </div>
            {meta.required_roles.length > 0 && (
              <div className="notice small">Required by the approval rules, in every chain: <b>{meta.required_roles.map(role).join(meta.mode === "sequential" ? ", then " : " or ")}</b>.</div>
            )}
            <p className="small muted" style={{ margin: 0 }}>The first rule that fits the employee wins.</p>
            {rules.map((r, i) => {
              const chain = view.chains[r.chain] || { action, steps: [] };
              return (
                <div key={r.id || i} className="panel panel-pad stack" style={{ gap: 8 }}>
                  <div className="row">
                    <span className="tag rule">{r.id || "new"}</span>
                    {draft ? <input value={r.label} onChange={(e) => edit((d) => { d.rules[view.rules.indexOf(r)].label = e.target.value; })} />
                      : <b>{r.label}</b>}
                    <span className="spacer" />
                    {draft && <>
                      <button className="btn small ghost" onClick={() => moveRule(r.id, -1)} disabled={i === 0}>Up</button>
                      <button className="btn small ghost" onClick={() => moveRule(r.id, 1)} disabled={i === rules.length - 1}>Down</button>
                      <button className="btn small ghost" onClick={() => edit((d) => { d.rules.splice(view.rules.indexOf(r), 1); })}>Remove rule</button>
                    </>}
                  </div>
                  <Conditions rule={r} draft={!!draft} opts={opts} amountUnit={meta.amount_unit} name={optionName}
                    onChange={(match) => edit((d) => { d.rules[view.rules.indexOf(r)].match = match; })} />
                  <div className="blocks">
                    {chain.steps.map((s, n) => (
                      <div key={n} className="block b-person">
                        <span className="block-n">{n + 1}</span>
                        <b>{describeStep(s, opts.users)}</b>
                        <small>as {role(s.role)}{s.skip_if_amount_under != null ? ` · skipped under ${s.skip_if_amount_under.toLocaleString("en-IN")}` : ""}</small>
                        {draft && <div className="row" style={{ gap: 4, marginTop: 4 }}>
                          <button className="btn small ghost" disabled={n === 0} onClick={() => edit((d) => { const st = d.chains[r.chain].steps; [st[n - 1], st[n]] = [st[n], st[n - 1]]; })}>←</button>
                          <button className="btn small ghost" disabled={n === chain.steps.length - 1} onClick={() => edit((d) => { const st = d.chains[r.chain].steps; [st[n + 1], st[n]] = [st[n], st[n + 1]]; })}>→</button>
                          <button className="btn small ghost" onClick={() => edit((d) => { d.chains[r.chain].steps.splice(n, 1); })}>Remove</button>
                        </div>}
                      </div>
                    ))}
                  </div>
                  {draft && <StepAdder opts={opts} onAdd={(s) => edit((d) => { d.chains[r.chain].steps.push(s); })} />}
                </div>
              );
            })}
            {!rules.length && <div className="empty">No chain for this approval yet: anyone with the required role decides. {draft ? "Add a rule below." : "Use Change the chains to add one."}</div>}
            {draft && <button className="btn" onClick={addRule}>Add a rule for {meta.label || plainAction(action)}</button>}
            {check && (check.ok ? (
              <div className="notice">
                <b>Valid.</b> Every chain still includes the approvers the approval rules require, and every rule can be reached. This becomes version {check.version}.
                {check.impact?.length > 0 ? (
                  <div className="small" style={{ marginTop: 8 }}>Approvals waiting now that would have different approvers (they keep their current ones):
                    <ul style={{ margin: "4px 0 0" }}>{check.impact.map((i: any) => <li key={i.queue_id}>{i.title} for {i.employee}: {i.now.join(" → ")} would become {i.after.join(" → ")}</li>)}</ul>
                  </div>
                ) : <div className="small" style={{ marginTop: 6 }}>No approval waiting right now would change.</div>}
              </div>
            ) : <div className="refusal"><b>Not valid.</b> {(check.errors || []).join(" · ")}</div>)}
          </section>

          <TestIt actions={data.actions.filter((a: any) => a.label || a.reserved)} people={people || []} />
        </div>
      </div>
    </>
  );
}

function Conditions({ rule, draft, opts, amountUnit, name, onChange }: { rule: Rule; draft: boolean; opts: any; amountUnit?: string; name: (k: string, id: string) => string; onChange: (m: any) => void }) {
  const [key, setKey] = useState("department");
  const [val, setVal] = useState("");
  const m = rule.match;
  const chips = KEYS.flatMap((k) => (m[k.key] || []).map((v: string) => ({ key: k.key, label: k.label, v })));
  const choices = (opts[key] || []).map((o: any) => (typeof o === "string" ? { id: o, name: o } : o));
  return (
    <div className="row small" style={{ flexWrap: "wrap", gap: 6 }}>
      <span className="muted">When:</span>
      {!chips.length && m.amount_over == null && <span>everyone</span>}
      {chips.map((c) => (
        <span key={c.key + c.v} className="tag">{c.label}: {name(c.key, c.v)}
          {draft && <button className="btn small ghost" style={{ padding: "0 4px" }} onClick={() => onChange({ ...m, [c.key]: m[c.key].filter((x: string) => x !== c.v) })}>×</button>}
        </span>
      ))}
      {m.amount_over != null && !draft && <span className="tag">more than {Number(m.amount_over).toLocaleString("en-IN")} {amountUnit || ""}</span>}
      {draft && <>
        <select value={key} onChange={(e) => { setKey(e.target.value); setVal(""); }}>{KEYS.map((k) => <option key={k.key} value={k.key}>{k.label}</option>)}</select>
        <select value={val} onChange={(e) => setVal(e.target.value)}><option value="">pick…</option>{choices.map((c: any) => <option key={c.id} value={c.id}>{c.name}</option>)}</select>
        <button className="btn small" disabled={!val} onClick={() => { onChange({ ...m, [key]: Array.from(new Set([...(m[key] || []), val])) }); setVal(""); }}>Add condition</button>
        {amountUnit && <label className="row" style={{ gap: 4 }}>more than
          <input type="number" style={{ width: 110 }} value={m.amount_over ?? ""} placeholder="any" onChange={(e) => onChange({ ...m, amount_over: e.target.value === "" ? null : Number(e.target.value) })} /> {amountUnit}</label>}
      </>}
    </div>
  );
}

function StepAdder({ opts, onAdd }: { opts: any; onAdd: (s: Step) => void }) {
  const [s, setS] = useState<Step>({ role: "reporting_manager", approver: "manager", level: 1 });
  const set = (patch: Partial<Step>) => setS({ ...s, ...patch });
  return (
    <div className="row small" style={{ flexWrap: "wrap", gap: 6 }}>
      <span className="muted">Add a step:</span>
      <select value={s.approver} onChange={(e) => set({ approver: e.target.value })}>{opts.approvers.map((a: string) => <option key={a} value={a}>{APPROVER[a] || a}</option>)}</select>
      {s.approver === "manager" && <input type="number" min={1} style={{ width: 50 }} value={s.level || 1} onChange={(e) => set({ level: Number(e.target.value) })} />}
      {s.approver === "position" && <select value={s.title || ""} onChange={(e) => set({ title: e.target.value })}><option value="">position…</option>{opts.position.map((p: string) => <option key={p}>{p}</option>)}</select>}
      {s.approver === "user" && <select value={s.user || ""} onChange={(e) => set({ user: e.target.value })}><option value="">person…</option>{opts.users.map((u: any) => <option key={u.id} value={u.id}>{u.name}</option>)}</select>}
      <span className="muted">as</span>
      <select value={s.role} onChange={(e) => set({ role: e.target.value })}>{opts.roles.map((r: string) => <option key={r} value={r}>{role(r)}</option>)}</select>
      <label className="row" style={{ gap: 4 }}>skip under <input type="number" style={{ width: 100 }} placeholder="never" value={s.skip_if_amount_under ?? ""} onChange={(e) => set({ skip_if_amount_under: e.target.value === "" ? null : Number(e.target.value) })} /></label>
      <button className="btn small" onClick={() => {
        const step: Step = { role: s.role, approver: s.approver };
        if (s.approver === "manager") step.level = s.level || 1;
        if (s.approver === "position") step.title = s.title;
        if (s.approver === "user") step.user = s.user;
        if (s.skip_if_amount_under != null) step.skip_if_amount_under = s.skip_if_amount_under;
        onAdd(step);
      }}>Add</button>
    </div>
  );
}

function TestIt({ actions, people }: { actions: any[]; people: any[] }) {
  const [person, setPerson] = useState("");
  const [action, setAction] = useState("leave.manager_approve");
  const [amount, setAmount] = useState("");
  const [result, setResult] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);
  async function test() {
    setErr(null);
    try { setResult(await api.post("/api/approvals/test", { action, person_id: person, amount: amount === "" ? null : Number(amount) })); }
    catch (e: any) { setErr(e.message); setResult(null); }
  }
  const chain = result?.chain;
  return (
    <section className="panel panel-pad stack">
      <h2 style={{ margin: 0 }}>Test it</h2>
      <p className="small muted" style={{ margin: 0 }}>Pick an employee and an approval to see who would approve it, step by step, and the rule that chose them.</p>
      <div className="row" style={{ flexWrap: "wrap", gap: 8 }}>
        <select value={person} onChange={(e) => setPerson(e.target.value)}>
          <option value="">Employee…</option>
          {people.map((p) => <option key={p.id} value={p.id}>{p.name} · {p.title} · {p.department}, {p.state}</option>)}
        </select>
        <select value={action} onChange={(e) => setAction(e.target.value)}>{actions.map((a) => <option key={a.action} value={a.action}>{a.label || plainAction(a.action)}</option>)}</select>
        <input type="number" placeholder="amount (days or ₹)" style={{ width: 150 }} value={amount} onChange={(e) => setAmount(e.target.value)} />
        <button className="btn primary" disabled={!person} onClick={test}>Show approvers</button>
      </div>
      {err && <div className="refusal">{err}</div>}
      {result && !chain && <div className="notice small">No chain applies, so the approval rules decide: any {result.fallback.roles.map(role).join(result.fallback.mode === "sequential" ? ", then any " : " or ")}.</div>}
      {chain && (
        <div className="stack" style={{ gap: 6 }}>
          <div className="small">Chosen by rule <span className="tag rule">{chain.rule_id}</span> {chain.rule_label ? `"${chain.rule_label}"` : ""} in approval chains v{chain.pack.split("@v")[1]}: {chain.chain_label}</div>
          <ol style={{ margin: 0 }}>
            {chain.steps.map((s: any) => (
              <li key={s.n}><b>{s.names.length ? s.names.join(", ") : `Any ${role(s.role)}`}</b> <span className="small muted">as {role(s.role)}: {s.why}</span></li>
            ))}
          </ol>
          {chain.skipped.length > 0 && <div className="small muted">Skipped: {chain.skipped.map((s: any) => `${role(s.role)} (${s.why.replace("skipped: ", "")})`).join(", ")}.</div>}
        </div>
      )}
    </section>
  );
}
