import { t as say } from "../languages";
import { useEffect, useState } from "react";
import { api, fmtTime } from "../api";
import { useApp } from "../context";
import { More, humanize, describeEvent, describeActor } from "../components/Pretty";

type Row = {
  id: string; display_name: string; title: string; grade: string; band: string; department: string; department_id: string;
  city: string; state: string; entity: string; entity_id: string; branch_id: string; manager_name: string | null; status: string;
};

const STATUS: Record<string, string> = { active: "Active", pre_joining: "Joining soon", on_notice: "On notice", exited: "Left" };

export default function People({ arg }: { arg: string | null }) {
  const { go, session } = useApp();
  const [structure, setStructure] = useState<any>(null);
  const [filters, setFilters] = useState({ q: "", department: "", branch: "", entity: "", grade: "", status: "" });
  const [list, setList] = useState<{ total: number; count: number; people: Row[] } | null>(null);

  useEffect(() => { api.get("/api/org/structure").then(setStructure).catch(() => setStructure({})); }, []);
  useEffect(() => {
    const qs = new URLSearchParams(Object.entries(filters).filter(([, v]) => v)).toString();
    const t = setTimeout(() => api.get(`/api/org/people${qs ? "?" + qs : ""}`).then(setList).catch(() => setList(null)), 200);
    return () => clearTimeout(t);
  }, [filters]);

  const set = (k: keyof typeof filters) => (e: any) => setFilters({ ...filters, [k]: e.target.value });
  const branches = (structure?.entities || []).flatMap((e: any) => e.branches);
  const selected = arg || null;
  if (selected && selected === (session.user as any).person_id) return <Profile id={selected} />;

  return (
    <>
      <div className="page-head">
        <h1>{say("People")}</h1>
        <p>Find anyone in {structure?.company?.name || "the company"}: their job, team and manager. Personal details are shown only to the people who need them.</p>
      </div>
      <div className="split">
        <section className="panel">
          <div className="panel-pad stack" style={{ paddingBottom: 8 }}>
            <input placeholder="Search by name or job title" value={filters.q} onChange={set("q")} />
            <div className="row" style={{ flexWrap: "wrap", gap: 6 }}>
              <select value={filters.department} onChange={set("department")}>
                <option value="">All departments</option>
                {(structure?.departments || []).map((d: any) => <option key={d.id} value={d.id}>{d.name}</option>)}
              </select>
              <select value={filters.entity} onChange={set("entity")}>
                <option value="">All companies</option>
                {(structure?.entities || []).map((e: any) => <option key={e.id} value={e.id}>{e.name}</option>)}
              </select>
              <select value={filters.branch} onChange={set("branch")}>
                <option value="">All offices</option>
                {branches.map((b: any) => <option key={b.id} value={b.id}>{b.city}</option>)}
              </select>
              <select value={filters.grade} onChange={set("grade")}>
                <option value="">All grades</option>
                {(structure?.grades || []).map((g: string) => <option key={g} value={g}>{g}</option>)}
              </select>
              <select value={filters.status} onChange={set("status")}>
                <option value="">Anyone</option>
                <option value="active">Active</option>
                <option value="pre_joining">Joining soon</option>
              </select>
            </div>
            {list && <div className="small muted">Showing {list.count} of {list.total} people</div>}
          </div>
          <table className="t">
            <tbody>
              {(list?.people || []).map((p) => (
                <tr key={p.id} className={`click ${selected === p.id ? "sel" : ""}`} onClick={() => go(`people/${p.id}`)}>
                  <td>
                    <b>{p.display_name}</b> {p.status !== "active" && <span className="tag warn">{STATUS[p.status] || humanize(p.status)}</span>}
                    <div className="small muted">{p.title} · {p.department} · {p.city}</div>
                  </td>
                </tr>
              ))}
              {list && !list.people.length && <tr><td className="empty">No one matches. Clear a filter or try part of a name.</td></tr>}
            </tbody>
          </table>
        </section>
        {selected ? <Profile id={selected} /> : (
          <section className="panel panel-pad">
            <p className="muted">Pick someone on the left to see their profile.</p>
            {structure?.me && <button className="btn" onClick={() => go(`people/${structure.me}`)}>Open my profile</button>}
          </section>
        )}
      </div>
    </>
  );
}

function Person({ p }: { p: any }) {
  const { go } = useApp();
  if (!p) return <span className="muted">—</span>;
  return <a href={`#/people/${p.id}`} onClick={(e) => { e.preventDefault(); go(`people/${p.id}`); }}>{p.name}</a>;
}

function Hidden({ s, what }: { s: any; what: string }) {
  return <p className="small muted">You can't see {what} for this person. {s?.rule}.</p>;
}

// Somebody who guides this person's work next to their manager. They see days away and can be asked for feedback; they approve nothing.
function SecondManagers({ p, reload }: { p: any; reload: () => void }) {
  const { toast } = useApp();
  const [staff, setStaff] = useState<any[] | null>(null);
  const [error, setError] = useState("");
  const change = async (url: string, body: object, done: string) => { setError(""); try { await api.post(url, body); toast(done); setStaff(null); reload(); } catch (e: any) { setError(e.message); } };
  return <div>{p.second_managers.map((m: any) => <div key={m.id} className="row"><Person p={m} />{p.may_set_second && <button className="btn small ghost" onClick={() => change(`/api/second-managers/${p.id}/${m.id}/remove`, {}, "Removed.")}>Remove</button>}</div>)}
    {p.may_set_second && p.second_managers.length < 2 && !staff && <button className="btn small ghost" onClick={() => api.get("/api/org/people").then((r) => setStaff(r.people || r))}>Add a second manager</button>}
    {staff && <select aria-label="Second manager" defaultValue="" onChange={(e) => change(`/api/second-managers/${p.id}`, { manager_id: e.target.value }, "Added. They can see days away, and approve nothing.")}><option value="" disabled>Choose a person</option>{staff.filter((s) => s.id !== p.id && s.id !== p.manager?.id).map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select>}
    {error && <div className="refusal small">{error}</div>}</div>;
}

function Profile({ id }: { id: string }) {
  const { users, toast } = useApp();
  const [p, setP] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);
  const [revealing, setRevealing] = useState<any>(null);
  const [revealed, setRevealed] = useState<Record<string, string>>({});

  const load = () => api.get(`/api/org/people/${id}`).then((d) => { setP(d); setErr(null); }).catch((e) => setErr(e.message));
  useEffect(() => { setP(null); setRevealed({}); setRevealing(null); load(); }, [id]);

  if (err) return <section className="panel panel-pad"><div className="refusal">{err}</div></section>;
  if (!p) return <section className="panel panel-pad muted">Loading…</section>;
  const j = p.job;

  return (
    <section className="panel panel-pad stack">
      <div>
        <h2 style={{ margin: 0 }}>{p.name}</h2>
        <div className="muted">{j.title} · {j.department}</div>
        <div className="row small" style={{ marginTop: 6, flexWrap: "wrap" }}>
          {p.status !== "active" && <span className="tag warn">{STATUS[p.status] || humanize(p.status)}</span>}
          {p.relation === "self" && <span className="tag ok">This is you</span>}
          {p.relation === "manager" && <span className="tag agent">In your team</span>}
        </div>
      </div>

      <div>
        <h3>Job</h3>
        <div className="kv">
          <div className="k">Grade</div><div>{j.grade}{j.band ? ` (${j.band})` : ""}</div>
          <div className="k">Department</div><div>{j.department || "—"}</div>
          <div className="k">Office</div><div>{j.branch ? `${j.branch}, ${j.state}` : "—"}</div>
          <div className="k">Employer</div><div>{j.entity || "—"}</div>
          <div className="k">Joined</div><div>{j.date_of_joining ? new Date(`${j.date_of_joining}T00:00:00`).toLocaleDateString("en-IN", { day: "numeric", month: "long", year: "numeric" }) : "—"}</div>
          <div className="k">Work email</div><div>{j.work_email || "—"}</div>
          <div className="k">Manager</div><div><Person p={p.manager} /></div>
          {(p.second_managers.length > 0 || p.may_set_second) && <><div className="k">Second managers</div><SecondManagers p={p} reload={load} /></>}
          {p.guides.length > 0 && <><div className="k">Also guides</div><div>{p.guides.map((g: any, i: number) => <span key={g.id}>{i > 0 && ", "}<Person p={g} /></span>)}</div></>}
          <div className="k">Reporting line</div><div>{p.chain.length ? p.chain.map((c: any, i: number) => <span key={c.id}>{i > 0 && " → "}<Person p={c} /></span>) : "Top of the company"}</div>
        </div>
      </div>

      {p.reports.length > 0 && (
        <div>
          <h3>Team ({p.reports.length})</h3>
          <div className="row small" style={{ flexWrap: "wrap", gap: 8 }}>
            {p.reports.map((r: any) => <span key={r.id} className="tag"><Person p={r} />&nbsp;· {r.title}</span>)}
          </div>
        </div>
      )}

      <div>
        <h3>Personal details</h3>
        {p.personal.length ? (
          <div className="kv">
            {p.personal.map((f: any) => (
              <span key={f.field} style={{ display: "contents" }}>
                <div className="k">{f.label}</div>
                <div className="row">
                  <span className={revealed[f.field] ? "" : "muted"}>{revealed[f.field] || "Hidden"}</span>
                  {f.revealable && !revealed[f.field] && <button className="btn" onClick={() => setRevealing({ ...f, purpose: f.purposes[0] || "", reason: "" })}>Show</button>}
                </div>
              </span>
            ))}
          </div>
        ) : <p className="small muted">None you can see.</p>}
        {p.personal_hidden > 0 && <p className="small muted">{p.personal_hidden} personal field{p.personal_hidden > 1 ? "s are" : " is"} not shown to your role ({p.policy}).</p>}
        {revealing && (
          <div className="notice stack" style={{ marginTop: 8 }}>
            <b>Why do you need to see {revealing.label.toLowerCase()}?</b>
            <div className="small">This is personal data. Viewing it is recorded in the history log and on {p.name}'s own record.</div>
            <label className="small">Purpose
              <select value={revealing.purpose} onChange={(e) => setRevealing({ ...revealing, purpose: e.target.value })}>
                {revealing.purposes.map((x: string) => <option key={x} value={x}>{humanize(x)}</option>)}
              </select>
            </label>
            <input placeholder="Reason, e.g. 'Correcting the March salary transfer'" value={revealing.reason}
              onChange={(e) => setRevealing({ ...revealing, reason: e.target.value })} />
            <div className="row">
              <button className="btn primary" onClick={() => api.post(`/api/org/people/${id}/reveal`, { field: revealing.field, purpose: revealing.purpose, reason: revealing.reason })
                .then((r) => { setRevealed({ ...revealed, [r.field]: r.value }); setRevealing(null); toast("Shown. This view was recorded."); load(); })
                .catch((e) => toast(e.message))}>Show it</button>
              <button className="btn" onClick={() => setRevealing(null)}>Cancel</button>
            </div>
          </div>
        )}
      </div>

      <div>
        <h3>Leave balance</h3>
        {p.leave.visibility === "full" ? (
          p.leave.value ? <div className="row small" style={{ flexWrap: "wrap" }}>{Object.entries(p.leave.value).map(([k, v]) => <span key={k} className="tag">{humanize(k)}: {String(v)} days</span>)}</div>
            : <p className="small muted">No leave balance on file yet.</p>
        ) : <Hidden s={p.leave} what="leave" />}
      </div>

      <div>
        <h3>Pay</h3>
        {p.pay.visibility === "full" ? <div className="small">Basic: ₹{Number(p.pay.value || 0).toLocaleString("en-IN")} a month</div> : <Hidden s={p.pay} what="pay" />}
      </div>

      <div>
        <h3>Documents</h3>
        {p.documents.visibility === "full" ? (
          p.documents.value.length ? <ul className="small">{p.documents.value.map((d: any, i: number) => <li key={i}>{humanize(d.title)} <span className="muted">· {humanize(d.status)}</span></li>)}</ul>
            : <p className="small muted">No documents yet.</p>
        ) : <Hidden s={p.documents} what="documents" />}
      </div>

      <div>
        <h3>History</h3>
        {p.history.visibility === "full" && <PastJob key={p.id} id={p.id} now={p.job} manager={p.manager?.name} />}
        {p.history.visibility === "full" ? (
          p.history.value.length ? (
            <More label={`Show ${p.history.value.length} events`}>
              <table className="t small"><tbody>
                {p.history.value.map((h: any, i: number) => (
                  <tr key={i}><td className="muted" style={{ whiteSpace: "nowrap" }}>{fmtTime(h.at)}</td>
                    <td>{describeEvent(h.what)}{h.outcome && h.outcome !== "ok" ? ` (${humanize(h.outcome)})` : ""}</td>
                    <td className="muted">{describeActor(h.by, users)}</td></tr>
                ))}
              </tbody></table>
            </More>
          ) : <p className="small muted">Nothing recorded yet.</p>
        ) : <Hidden s={p.history} what="history" />}
      </div>
      <p className="small muted">What you can see here is set by {p.policy}.</p>
    </section>
  );
}

// The job on a day in the past. Anything different from today is marked.
function PastJob({ id, now, manager }: { id: string; now: any; manager?: string }) {
  const [day, setDay] = useState("");
  const [then, setThen] = useState<any>(null);
  const [error, setError] = useState("");
  const look = async (chosen: string) => {
    setDay(chosen); setThen(null); setError("");
    if (!chosen) return;
    try { setThen(await api.get(`/api/org/people/${id}/on/${chosen}`)); } catch (e: any) { setError(e.message || "That day could not be shown."); }
  };
  const today: any = { ...now, manager };
  const rows = [["title", "Job"], ["grade", "Grade"], ["department", "Department"], ["branch", "Office"], ["entity", "Company"], ["manager", "Manager"]];
  return <div className="stack" style={{ marginBottom: 12 }}>
    <label className="row small">See the job as it was on <input type="date" value={day} onChange={(e) => look(e.target.value)} style={{ width: "auto" }} /></label>
    {error && <p className="small">{error}</p>}
    {then && <><table className="t small"><tbody>{rows.map(([key, label]) => <tr key={key}><td className="muted">{label}</td><td>{then.job[key] || "Not recorded"}{(then.job[key] || "") !== (today[key] || "") && <span className="tag warn" style={{ marginLeft: 8 }}>Now {today[key] || "none"}</span>}</td></tr>)}</tbody></table>
      <p className="small muted">{then.records_begin ? `Our records begin on ${new Date(then.records_begin).toLocaleDateString("en-IN", { day: "numeric", month: "long", year: "numeric" })}. This is the earliest job we know.` : then.moves_since ? `Changed ${then.moves_since === 1 ? "once" : `${then.moves_since} times`} since then.` : "Nothing has changed since then."}</p></>}
  </div>;
}
