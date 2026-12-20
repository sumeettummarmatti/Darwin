import { t as say } from "../languages";
import { useState } from "react";
import { Bot, Check, Plus, Sparkles } from "lucide-react";
import { api, fmtTime } from "../api";
import { usePoll } from "../hooks";

// My career: where you stand on your path (decided by the career rules), what the AI suggests you learn next,
// internal openings, and "I'm interested". Moves are your manager's decision. Managers also see their team here.

const input = { border: "1px solid var(--line)", borderRadius: "var(--r-sm)", padding: "6px 8px", background: "var(--surface)" };
const TONE: Record<string, string> = { ready: "ok", nearly: "rule", building: "" };

export default function Career() {
  const [data, reload, error] = usePoll<any>("/api/career", 0);
  const [team, reloadTeam] = usePoll<any>("/api/career/team", 0);
  const refresh = () => { reload(); reloadTeam(); };
  return (
    <>
      <div className="page-head">
        <h1>{say("My career")}</h1>
        <p>Your next step and what it takes, worked out from the company's career rules. The AI only explains and suggests; your manager and then your HR partner decide on any move.</p>
      </div>
      {error && <section className="panel panel-pad small muted">{error}</section>}
      {data && <Mine data={data} onChange={refresh} />}
      {team && team.people.length > 0 && <Team levels={team.levels} people={team.people} onChange={refresh} />}
    </>
  );
}

function Mine({ data, onChange }: { data: any; onChange: () => void }) {
  const s = data.standing;
  const [skill, setSkill] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  async function interested(opening_id?: string) {
    try {
      const r = await api.post("/api/career/interested", { opening_id: opening_id || "", idempotency_key: `car-${opening_id || "next"}-${s.next?.step}` });
      setMsg(`Sent to your manager: ${r.state_label}.`); onChange();
    } catch (e: any) { setMsg(e.message); }
  }
  const [level, setLevel] = useState(3);
  const [learned, setLearned] = useState("");
  async function add() { await api.post("/api/career/skills", { skill, level, learned }); setSkill(""); setLearned(""); onChange(); }
  return (
    <div className="split main-first">
      <div className="stack" style={{ gap: 16 }}>
        <section className="panel panel-pad stack" style={{ gap: 8 }}>
          <span className="small muted">{s.title || "Your role"} · {s.months_in_role} months in role</span>
          <h2 style={{ margin: 0 }}>{s.label}</h2>
          {s.readiness && <span><span className={`tag ${TONE[s.readiness] || ""}`}>{s.readiness === "ready" ? "Ready" : s.readiness === "nearly" ? "Nearly ready" : "Building up"}</span>
            <span className="small muted"> · decided by rules {s.rule.rule_ids.join(", ")} in {s.rule.pack}</span></span>}
          {s.next && (
            <div className="stack small" style={{ gap: 4 }}>
              <b>What {s.next.title} needs</b>
              <span>{s.next.min_months} months in your current role {s.months_short ? `(${s.months_short} to go)` : "✓"}</span>
              {s.next.required.map((r: any) => <span key={r.skill} className="skill-gap"><span>{r.have ? "✓" : "○"} {r.label}</span><Level now={r.level} need={s.next.level_needed} levels={data.levels} /></span>)}
            </div>
          )}
          {data.ai && (
            <div className="notice small"><Sparkles size={13} /> {data.ai.explanation}<div style={{ marginTop: 4 }}><b>Try this:</b> {data.ai.suggestion}</div>
              <div className="muted">Written by AI to explain the rule's result. It cannot change it.</div></div>
          )}
          {s.next && <div><button className="btn primary" onClick={() => interested()}>I'm interested in {s.next.title}</button></div>}
          {msg && <div className="small muted">{msg}</div>}
        </section>
        <section className="panel panel-pad stack" style={{ gap: 6 }}>
          <h2 style={{ margin: 0 }}>My skills</h2>
          <span className="small muted">Only skills your manager has confirmed count towards your next step.</span>
          {s.skills.map((k: any) => <span key={k.skill} className="small">{k.label}, {data.levels[k.level].toLowerCase()}{k.learned && ` (${k.learned})`} · {k.status === "confirmed" ? <b>confirmed by {k.confirmed_by}</b> : <span className="muted">waiting for your manager</span>}</span>)}
          {!s.skills.length && <span className="small muted">No skills yet. Add what you are good at below.</span>}
          <div className="row" style={{ gap: 6 }}>
            <select style={input} value={skill} onChange={(e) => setSkill(e.target.value)}>
              <option value="">Choose a skill…</option>
              {data.skill_choices.map((c: any) => <option key={c.skill} value={c.skill}>{c.label}</option>)}
            </select>
            <select style={input} aria-label="How well you know it" value={level} onChange={(e) => setLevel(+e.target.value)}>{Object.entries(data.levels).map(([n, l]) => <option key={n} value={n}>{n}. {l as string}</option>)}</select>
            <input style={input} aria-label="Where you learned it" placeholder="Where you learned it" value={learned} maxLength={120} onChange={(e) => setLearned(e.target.value)} />
            <button className="btn small" disabled={!skill} onClick={add}><Plus size={13} /> Add</button>
          </div>
        </section>
      </div>
      <div className="stack" style={{ gap: 16 }}>
        <section className="panel panel-pad stack" style={{ gap: 6 }}>
          <h2 style={{ margin: 0 }}>Internal openings</h2>
          {data.openings.map((o: any) => (
            <div key={o.id} className="row small" style={{ gap: 6 }}>
              <span><b>{o.title}</b> · {o.location}</span><span className="spacer" />
              {o.step && <button className="btn small" onClick={() => interested(o.id)}>I'm interested</button>}
            </div>
          ))}
          {!data.openings.length && <span className="small muted">No openings right now.</span>}
        </section>
        <section className="panel panel-pad stack" style={{ gap: 6 }}>
          <h2 style={{ margin: 0 }}>My requests</h2>
          {data.requests.map((r: any) => <span key={r.id} className="small"><b>{r.target_title}</b> · {r.state_label} <span className="muted">({fmtTime(r.requested_at)})</span></span>)}
          {!data.requests.length && <span className="small muted">Press "I'm interested" to tell your manager.</span>}
        </section>
      </div>
    </div>
  );
}

// The confirmed level out of five, with a mark at the level the next role needs.
function Level({ now, need, levels }: { now: number; need: number; levels: Record<string, string> }) {
  return <span className="skill-level" title={`${now ? `You: ${levels[now]}` : "Not confirmed yet"}. Needed: ${levels[need]}`}>{[1, 2, 3, 4, 5].map((n) => <i key={n} className={`${n <= now ? "on" : ""} ${n === need ? "need" : ""}`} />)}<span className="small muted">{now ? `Level ${now}` : "Not confirmed"}, needs {need}</span></span>;
}

function Team({ people, levels, onChange }: { people: any[]; levels: Record<string, string>; onChange: () => void }) {
  const [msg, setMsg] = useState<Record<string, string>>({});
  const [picked, setPicked] = useState<Record<string, number>>({});
  async function confirm(pid: string, skill: string, level: number) { await api.post(`/api/career/team/${pid}/skills/${skill}/confirm`, { level }); onChange(); }
  async function decide(r: any, decision: string) {
    try { await api.post(`/api/career/requests/${r.id}/decide`, { decision, context_hash: r.task.context_hash }); onChange(); }
    catch (e: any) { setMsg({ ...msg, [r.id]: e.message }); }
  }
  async function askAi(r: any) {
    const out = await api.post(`/api/career/requests/${r.id}/ask-ai-to-approve`);
    setMsg({ ...msg, [r.id]: out.refused ? "Refused: the AI cannot approve a move. Logged in the history." : "Not refused?" });
  }
  return (
    <section className="panel" style={{ marginTop: 16 }}>
      <div className="panel-pad"><h2 style={{ margin: 0 }}>My team</h2></div>
      <table className="t">
        <thead><tr><th>Person</th><th>Next step (by rule)</th><th>Skills</th><th>Requests</th></tr></thead>
        <tbody>
          {people.map((p) => (
            <tr key={p.person_id}>
              <td><b>{p.name}</b><div className="small muted">{p.title}</div></td>
              <td>{p.label}</td>
              <td className="small">{p.skills.map((k: any) => (
                <div key={k.skill} className="row" style={{ gap: 6, marginBottom: 4 }}>{k.label} <select style={input} aria-label={`Level of ${k.label} for ${p.name}`} value={k.status === "confirmed" ? k.level : picked[`${p.person_id}${k.skill}`] ?? k.level} onChange={(e) => k.status === "confirmed" ? confirm(p.person_id, k.skill, +e.target.value) : setPicked({ ...picked, [`${p.person_id}${k.skill}`]: +e.target.value })}>{Object.entries(levels).map(([n, l]) => <option key={n} value={n}>{n}. {l}</option>)}</select>{k.status === "confirmed" ? "✓" : <button className="btn small" onClick={() => confirm(p.person_id, k.skill, picked[`${p.person_id}${k.skill}`] ?? k.level)}><Check size={12} /> Confirm</button>}</div>
              ))}</td>
              <td className="small">{p.requests.map((r: any) => (
                <div key={r.id} className="stack" style={{ gap: 4 }}>
                  <span>{r.target_title} · {r.state_label}</span>
                  {r.task && <div className="row" style={{ gap: 4 }}>
                    <button className="btn small primary" onClick={() => decide(r, "approve")}>Support the move</button>
                    <button className="btn small" onClick={() => decide(r, "reject")}>Not now</button>
                    <button className="btn small ghost" title="Governance demo" onClick={() => askAi(r)}><Bot size={12} /> Ask the AI to approve</button>
                  </div>}
                  {msg[r.id] && <span style={{ color: "var(--seal)" }}>{msg[r.id]}</span>}
                </div>
              ))}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}
