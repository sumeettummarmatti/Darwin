import { t as say } from "../languages";
import { useEffect, useState } from "react";
import { api } from "../api";
import { useApp } from "../context";
import { ChatWindow } from "../components/ChatWindow";
import { More } from "../components/Pretty";

// HR Autopilot inside Microsoft Teams, without Teams. Typed messages take the same path as a real Teams message
// (POST /api/teams/preview, then the bot's activity handler), as the signed-in person.

const EXAMPLES = ["I need leave next Monday and Tuesday", "Who is my manager?", "approve my leave", "Show my payslip"];

/** One Adaptive Card, as Teams would draw it. */
function AdaptiveCard({ card }: { card: any }) {
  return (
    <div className="chat-card">
      {(card.body || []).map((b: any, i: number) => b.type === "FactSet"
        ? <dl key={i} className="card-facts">{b.facts.map((f: any, j: number) => <div key={j}><dt>{f.title}</dt><dd>{f.value}</dd></div>)}</dl>
        : b.weight === "Bolder" ? <h3 key={i}>{b.text}</h3> : <p key={i} className={b.isSubtle ? "muted small" : ""}>{b.text}</p>)}
      <div className="card-actions">{(card.actions || []).map((a: any, i: number) => <a key={i} href={a.url} target="_blank" rel="noreferrer">{a.title}</a>)}</div>
      <More label="Show the card as Teams receives it"><pre className="small">{JSON.stringify(card, null, 2)}</pre></More>
    </div>
  );
}

export default function TeamsPreview({ pages = [] }: { arg?: string | null; pages?: { id: string; label: string }[] }) {
  const { user, setUser } = useApp();
  const [linked, setLinked] = useState<any>(null);
  const [whose, setWhose] = useState(user.id);
  const [cards, setCards] = useState<any>(null);
  const [cardsError, setCardsError] = useState("");
  useEffect(() => { api.get("/api/teams/linked").then(setLinked).catch(() => setLinked(null)); setWhose(user.id); }, [user.id]);
  useEffect(() => {
    setCardsError("");
    api.get(`/api/teams/cards/${whose}`).then(setCards).catch((e: any) => { setCards(null); setCardsError(e.message); });
  }, [whose]);

  const [feed, setFeed] = useState<any>(null);
  const loadFeed = () => api.get("/api/teams/feed").then(setFeed).catch(() => {});
  useEffect(() => { setFeed(null); loadFeed(); const t = setInterval(loadFeed, 8000); return () => clearInterval(t); }, [user.id]);
  const side = { feed, pages, seen: () => { api.post("/api/teams/seen", {}).then(loadFeed); }, clear: () => { api.post("/api/teams/chat/clear", {}); } };

  async function ask(text: string, sendTo?: string, anonymous?: boolean) {
    const { card } = linked?.me_linked && !sendTo ? await api.post("/api/teams/card", { text }) : { card: null };
    if (card) return { card };
    const { reply } = await api.post("/api/teams/preview", { text, send_to: sendTo, anonymous });
    const attached = (reply?.attachments || []).map((a: any) => a.content);
    return attached.length ? { extra: <>{attached.map((c: any, i: number) => <AdaptiveCard key={i} card={c} />)}</> } : { text: reply?.text || "", choices: reply?.suggestedActions?.actions.map((a: any) => a.value) };
  }

  const people: any[] = linked?.people || [];
  const count = cards?.linked ? cards.cards.length : 0;
  return (
    <>
      <h1 className="sr-only">{say("Teams preview")}</h1>
      <ChatWindow teams side={side} key={user.id} name={user.name} ask={ask} examples={EXAMPLES}
        note="This is a preview. Connecting it to a real Teams account needs the company's Microsoft administrator."
        picker={<label className="convo-as">Signed in as<select value={user.id} onChange={(e) => setUser(e.target.value)} aria-label="Person">
          {!people.some((p) => p.id === user.id) && <option value={user.id}>{user.name} (not linked)</option>}{people.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select></label>}
        waiting={{ count, body: <>
          <div className="row"><h3>Cards waiting in Teams</h3><span className="spacer" />
            {linked?.may_preview_others && <select value={whose} onChange={(e) => setWhose(e.target.value)} aria-label="Whose cards"><option value={user.id}>Mine</option>{people.filter((p) => p.id !== user.id).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select>}</div>
          <p>One card for each item waiting for this person. Nothing is approved in Teams: a card opens HR Autopilot, where the decision gets a receipt.</p>
          {cardsError && <div className="refusal">{cardsError}</div>}
          {cards && !cards.linked && <p className="muted">{cards.user.name} isn't linked to Teams, so no cards would be sent.</p>}
          {cards?.linked && !count && <p className="muted">Nothing is waiting for {cards.user.name}.</p>}
          <div className="card-grid">{cards?.linked && cards.cards.slice(0, 8).map((c: any) => <AdaptiveCard key={c.queue_id} card={c.card} />)}</div>
          {count > 8 && <p className="muted">and {count - 8} more.</p>}</> }} />
    </>
  );
}
