import { t as say } from "../languages";
import { useState } from "react";
import { api, fmtTime } from "../api";
import { useApp } from "../context";
import { usePoll } from "../hooks";
import StandIn from "../components/StandIn";
import { Decision, readDecisions, saveSheet } from "../decisionSheet";
import { KIND_LABEL, Packet, chainCanDecide } from "../components/Packet";
import { humanize, plainAction } from "../components/Pretty";

export default function Inbox() {
  const { user, go, toast } = useApp();
  const [picked, setPicked] = useState<string[]>([]);
  const [reason, setReason] = useState("");
  const [problem, setProblem] = useState("");
  const [sending, setSending] = useState(false);
  const [tab, setTab] = useState<"mine" | "all" | "receipts">("mine");
  const [items, reload] = usePoll<any[]>(`/api/queue?status=open&user_id=${user.id}`, 2500);
  const [receipts] = usePoll<any[]>(tab === "receipts" ? "/api/receipts" : null, 4000);
  const [selId, setSelId] = useState<string | null>(null);
  // An item with an approval chain is "mine" only when its next step names me (or my role, when it names nobody).
  const mine = (i: any) => (i.packet?.approver_chain ? chainCanDecide(i, user) : i.can_decide);
  const [area, setArea] = useState<string | null>(null);
  const waiting = (items || []).filter((i) => tab === "all" || mine(i));
  const areas = Object.entries(waiting.reduce<Record<string, number>>((n, i) => ({ ...n, [i.area]: (n[i.area] || 0) + 1 }), {})).sort((a, b) => b[1] - a[1]);
  const list = waiting.filter((i) => !areas.some(([a]) => a === area) || i.area === area);
  const chosen = list.filter((i) => i.together && picked.includes(i.id));
  const joinable = list.filter((i) => i.together);
  const together = (decision: "approve" | "reject") => send(chosen.map((i) => ({ id: i.id, context_hash: i.context_hash, decision, note: reason })));
  async function fromSheet(file?: File) {
    if (!file) return;
    const read = readDecisions(await file.text());
    if (typeof read === "string") return setProblem(read);
    send(read);
  }
  async function send(items: Decision[]) {
    setSending(true); setProblem("");
    try {
      const r = await api.post("/api/decide-together", { items });
      const left = r.results.filter((x: any) => !x.ok);
      const said = items.filter((i) => r.results.find((x: any) => x.id === i.id)?.ok);
      toast([["approve", "approved"], ["reject", "turned down"]].map(([d, word]) => [said.filter((i) => i.decision === d).length, word]).filter(([n]) => n).map((x) => x.join(" ")).join(", ") + "." );
      setPicked(left.map((x: any) => x.id)); setReason("");
      if (left.length) setProblem(`${left.length} not decided: ${left[0].why}.`);
      reload();
    } catch (e: any) { setProblem(e.message); } finally { setSending(false); }
  }
  const sel = list.find((i) => i.id === selId) || list[0];

  return (
    <>
      <div className="page-head">
        <h1>{say("Approvals")}</h1>
        <p>Things only a person can decide. Each one shows what HR Autopilot worked out and asks one question.</p>
      </div>
      <div className="row" style={{ marginBottom: 12 }}>
        <button className={`btn small ${tab === "mine" ? "primary" : ""}`} onClick={() => setTab("mine")}>For {user.name.split(" ")[0]}</button>
        <button className={`btn small ${tab === "all" ? "primary" : ""}`} onClick={() => setTab("all")}>Everyone's</button>
        <button className={`btn small ${tab === "receipts" ? "primary" : ""}`} onClick={() => setTab("receipts")}>Past decisions</button>
      </div>

      {tab === "receipts" ? <Receipts rows={receipts || []} /> : (
        <div className="split task-box">
          <nav className="task-areas" aria-label="Kinds of request">
            <button className={areas.some(([a]) => a === area) ? "" : "on"} onClick={() => setArea(null)}>All requests<span>{waiting.length}</span></button>
            {areas.map(([a, count]) => <button key={a} className={a === area ? "on" : ""} onClick={() => setArea(a)}>{humanize(a)}<span>{count}</span></button>)}
            <StandIn />
          </nav>
          <section className="panel">
            {joinable.length > 1 && <div className="together-bar">
              <label><input type="checkbox" checked={chosen.length === joinable.length} onChange={(e) => setPicked(e.target.checked ? joinable.map((i) => i.id) : [])} />{chosen.length ? `${chosen.length} chosen` : "Choose all"}</label>
              {!chosen.length && <><button className="btn small ghost" onClick={() => saveSheet(joinable)}>Download</button>
                <label className="btn small ghost">Import<input type="file" accept=".csv,text/csv" hidden onChange={(e) => { fromSheet(e.target.files?.[0]); e.target.value = ""; }} /></label></>}
              {!!chosen.length && <><input aria-label="Reason" placeholder="Reason, needed to turn down" value={reason} onChange={(e) => setReason(e.target.value)} />
                <button className="btn small primary" disabled={sending} onClick={() => together("approve")}>Approve {chosen.length}</button><button className="btn small" disabled={sending || reason.trim().length < 5} onClick={() => together("reject")}>Turn down {chosen.length}</button></>}
            </div>}
            {problem && <div className="refusal small">{problem}</div>}
            <table className="t">
              <tbody>
                {list.map((i) => (
                  <tr key={i.id} className={`click ${sel?.id === i.id ? "sel" : ""}`} onClick={() => setSelId(i.id)}>
                    <td>
                      <div className="row">{i.together && joinable.length > 1 && <input type="checkbox" aria-label={`Choose: ${i.question}`} checked={picked.includes(i.id)} onClick={(e) => e.stopPropagation()} onChange={(e) => setPicked(e.target.checked ? [...picked, i.id] : picked.filter((x) => x !== i.id))} />}<span className={`tag ${i.kind === "reserved" || i.kind === "route_only" ? "seal" : i.kind === "objection" ? "rule" : "warn"}`}>{KIND_LABEL[i.kind] || humanize(i.kind)}</span>
                        <span className="small muted">{fmtTime(i.created_at)}</span></div>
                      <div style={{ marginTop: 4 }}>{i.together ? i.question : i.title}</div>
                      <div className="small muted">{i.packet?.subject?.display_name || i.packet?.subject_id || ""}</div>
                    </td>
                  </tr>
                ))}
                {!list.length && <tr><td className="empty">Nothing waiting for {tab === "mine" ? user.name.split(" ")[0] : "anyone"}. Use "Demo: switch user" at the top to see someone else's.</td></tr>}
              </tbody>
            </table>
          </section>
          <section className="panel panel-pad">
            {sel ? (
              <>
                <Packet key={sel.id} item={sel} onDecided={() => { reload(); setSelId(null); }} />
                {sel.run_id && <button className="btn small ghost" style={{ marginTop: 12 }} onClick={() => go(`runs/${sel.run_id}`)}>Open the process</button>}
              </>
            ) : <div className="empty">Pick one on the left.</div>}
          </section>
        </div>
      )}
    </>
  );
}

function Receipts({ rows }: { rows: any[] }) {
  const [verified, setVerified] = useState<Record<string, boolean>>({});
  async function verify(id: string) {
    const r = await fetch(`/api/receipts/${id}/verify`).then((x) => x.json());
    setVerified((v) => ({ ...v, [id]: r.matches }));
  }
  if (!rows.length) return <div className="panel empty">No decisions yet.</div>;
  return (
    <div className="grid g2">
      {rows.map((r) => (
        <section key={r.id} className="panel panel-pad row" style={{ alignItems: "flex-start", gap: 20 }}>
          <div className={`seal-stamp ${r.decision === "approve" ? "" : "ok"}`}>
            <b>{({ approve: "Approved", reject: "Rejected", acknowledge: "Received", accept_draft: "Accepted", abort: "Stopped", proceed: "Went ahead", skip_step: "Skipped" } as Record<string, string>)[r.decision] || humanize(r.decision)}</b>
          </div>
          <div className="stack" style={{ gap: 6, minWidth: 0 }}>
            <b>{plainAction(r.action)}</b>
            <div className="small">{r.approver.name} · {fmtTime(r.decided_at)}</div>
            {r.note && <div className="small">“{r.note}”</div>}
            <div className="row">
              <button className="btn small" onClick={() => verify(r.id)}>Check it wasn't changed</button>
              {r.id in verified && <span className={`tag ${verified[r.id] ? "ok" : "seal"}`}>{verified[r.id] ? "Matches what they saw" : "Doesn't match"}</span>}
            </div>
          </div>
        </section>
      ))}
    </div>
  );
}
