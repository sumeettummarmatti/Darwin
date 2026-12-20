import { t as say } from "../languages";
import { api } from "../api";
import { useApp } from "../context";
import { ChatWindow } from "../components/ChatWindow";
import { humanize } from "../components/Pretty";

const EXAMPLES: Record<string, string[]> = {
  "USR-4821": ["What do I need to bring on day one?", "When will I get my Form 16 for this year?", "When is my laptop issued?"],
  "USR-3310": ["How many casual leaves do I have?", "I need leave next Monday and Tuesday", "My laptop is not working", "I want to resign. My manager has been bullying me in reviews.", "Book 9 days of earned leave from 2026-12-21"],
  "USR-2207": ["I have been harassed by a colleague after the offsite", "Apply leave tomorrow", "What is the notice period?"],
};

/** Where an answer came from, whether AI was used, and the page that has the rest. */
function Proof({ r }: { r: any }) {
  const { go } = useApp();
  return (
    <div className="proof">
      {r.citations?.length > 0 && <span className="tag rule">Source: {r.citations.map((c: any) => c.clause || humanize(c.field || "")).join(", ")}</span>}
      {r.tier !== undefined && <span className={`tag ${r.tier ? "agent" : ""}`}>{r.tier ? "Used AI" : r.recognised_locally ? "Recognised on our own server" : "No AI needed"}</span>}
      {r.queue_id && <span className="tag seal">{r.noticed_by_matcher ? "Passed to a person. No AI judged or summarised it." : "Passed to a person. The AI didn't read it."}</span>}
      {r.link && <button className="btn small ghost" onClick={() => go(r.link.route.replace(/^#\//, ""))}>{r.link.label}</button>}
      {r.run_id && r.link?.route !== `#/runs/${r.run_id}` && <button className="btn small ghost" onClick={() => go(`runs/${r.run_id}`)}>Open the process</button>}
    </div>
  );
}

export default function Chat() {
  const { users, user, setUser } = useApp();
  const employees = users.filter((u) => u.person_id);
  const speaker = employees.find((u) => u.id === user.id) || employees[0];

  async function ask(text: string, sendTo?: string, anonymous?: boolean) {
    const r = await api.post("/api/intent", { user_id: speaker.id, text, channel: "slack", send_to: sendTo, anonymous });
    return { text: r.reply, choices: r.choices, card: r.draft_ticket && { kind: "ticket", values: r.draft_ticket }, extra: <Proof r={r} /> };
  }

  return (
    <>
      <h1 className="sr-only">{say("Chat")}</h1>
      <ChatWindow key={speaker.id} name={speaker.name} ask={ask} examples={EXAMPLES[speaker.id]} picker={
        <label className="convo-as">Talking as<select value={speaker.id} onChange={(e) => setUser(e.target.value)} aria-label="Employee">{employees.map((u) => <option key={u.id} value={u.id}>{u.name}</option>)}</select></label>} />
    </>
  );
}
