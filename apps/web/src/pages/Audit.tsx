import { t as say } from "../languages";
import { useState } from "react";
import { ShieldAlert, ShieldCheck } from "lucide-react";
import { api, fmtTime } from "../api";
import { usePoll } from "../hooks";
import { Tabs } from "../components/Pretty";
import { AuditList } from "./Runs";

const KINDS: Record<string, string> = {
  reserved: "Approvals", human: "People's decisions", policy: "Rule checks", connector: "Other systems",
  model: "AI use", devils_advocate: "Devil's Advocate", governance: "Safety controls", step: "Steps", system: "System",
};

export default function Audit() {
  const [kind, setKind] = useState("");
  const [entries] = usePoll<any[]>(`/api/audit?limit=150${kind ? `&kind=${kind}` : ""}`, 3000);
  const [verify, reloadVerify] = usePoll<any>("/api/audit/verify", 3000);
  async function tamper() { await api.post("/api/audit/tamper"); reloadVerify(); }
  async function repair() { await api.post("/api/audit/repair"); reloadVerify(); }

  const [tab, setTab] = useState("log");
  return (
    <>
      <div className="page-head">
        <h1>{say("History log")}</h1>
        <p>Everything HR Autopilot did, in order. Each entry is locked to the one before, so a secret edit gets caught.</p>
      </div>
      <Tabs tabs={[["log", "Everything"], ["emails", "Emails sent"]]} at={tab} pick={setTab} />
      {tab === "emails" ? <Emails /> : <>
      <section className="panel panel-pad row" style={{ marginBottom: 16, gap: 16 }}>
        {verify?.ok ? <ShieldCheck size={34} color="var(--ok)" /> : <ShieldAlert size={34} color="var(--seal)" />}
        <div>
          <b style={{ fontSize: 18 }}>{verify ? (verify.ok ? `Untouched. All ${verify.checked} entries check out.` : `Someone changed entry ${verify.broken_at}.`) : "Checking…"}</b>
          {!verify?.ok && <div className="small muted">Every entry after it can no longer be trusted until it's put back.</div>}
        </div>
        <span className="spacer" />
        <button className="btn seal" onClick={tamper}>Secretly edit an old entry</button>
        <button className="btn" onClick={repair}>Put it back</button>
      </section>
      <section className="panel">
        <div className="row panel-pad" style={{ paddingBottom: 6 }}>
          <h2 style={{ margin: 0 }}>Latest</h2><span className="spacer" />
          <select value={kind} onChange={(e) => setKind(e.target.value)} aria-label="Filter by kind">
            <option value="">Everything</option>
            {Object.entries(KINDS).map(([k, label]) => <option key={k} value={k}>{label}</option>)}
          </select>
        </div>
        <AuditList entries={entries || []} />
      </section>
      </>}
    </>
  );
}

// Who was written to, when and about what. The words stay with the people they were for.
function Emails() {
  const [data] = usePoll<any>("/api/emails", 0);
  if (!data) return <p className="muted">Loading…</p>;
  if (!data.emails.length) return <p className="empty">No email has been sent yet.</p>;
  return <section className="panel panel-pad"><p className="small muted">The newest {data.newest}. The words inside each email are not shown here.</p>
    <table className="t"><thead><tr><th>Sent</th><th>To</th><th>About</th></tr></thead><tbody>{data.emails.map((m: any) => <tr key={m.id}><td className="muted" style={{ whiteSpace: "nowrap" }}>{fmtTime(m.at)}</td><td>{m.to}</td><td>{m.about}</td></tr>)}</tbody></table></section>;
}
