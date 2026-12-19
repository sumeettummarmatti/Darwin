import { t as say } from "../languages";
import { FormEvent, useEffect, useRef, useState } from "react";
import { MessageSquare } from "lucide-react";
import { api } from "../api";
import { useApp } from "../context";
import { More } from "../components/Pretty";

// What the Teams bot would show, without Teams. Messages go through the same code path as a real
// Teams message (POST /api/teams/preview → the bot's activity handler), as the signed-in person.

type Msg = { from: "user" | "bot"; text: string; name: string; reply?: any };

const SUGGESTIONS = ["How many casual leaves do I have?", "approve my leave", "Who is my manager?", "What is the notice period?"];

function AdaptiveCard({ card }: { card: any }) {
  return (
    <div className="panel panel-pad" style={{ marginTop: 8, maxWidth: 520 }}>
      {(card.body || []).map((b: any, i: number) => {
        if (b.type === "TextBlock")
          return <div key={i} className={b.isSubtle ? "small muted" : ""} style={{ fontWeight: b.weight === "Bolder" ? 700 : 400, marginBottom: 6 }}>{b.text}</div>;
        if (b.type === "FactSet")
          return (
            <div key={i} className="small" style={{ marginBottom: 6 }}>
              {b.facts.map((f: any, j: number) => <div key={j}><b>{f.title}:</b> {f.value}</div>)}
            </div>
          );
        return null;
      })}
      <div className="row" style={{ marginTop: 8 }}>
        {(card.actions || []).map((a: any, i: number) => (
          <a key={i} className="btn small" href={a.url} target="_blank" rel="noreferrer">{a.title}</a>
        ))}
      </div>
      <More label="Show the card as Teams receives it">
        <pre className="small" style={{ whiteSpace: "pre-wrap" }}>{JSON.stringify(card, null, 2)}</pre>
      </More>
    </div>
  );
}

export default function TeamsPreview() {
  const { user, setUser } = useApp();
  const [linked, setLinked] = useState<any>(null);
  const [log, setLog] = useState<Record<string, Msg[]>>({});
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [cardsFor, setCardsFor] = useState<string>(user.id);
  const [cards, setCards] = useState<any>(null);
  const [cardsError, setCardsError] = useState<string | null>(null);
  const end = useRef<HTMLDivElement>(null);
  const msgs = log[user.id] || [];

  useEffect(() => { api.get("/api/teams/linked").then(setLinked).catch(() => setLinked(null)); }, [user.id]);
  useEffect(() => { setCardsFor(user.id); }, [user.id]);
  useEffect(() => {
    setCardsError(null);
    api.get(`/api/teams/cards/${cardsFor}`).then(setCards).catch((e: any) => { setCards(null); setCardsError(e.message); });
  }, [cardsFor]);
  useEffect(() => { end.current?.scrollIntoView({ behavior: "smooth" }); }, [msgs.length]);

  async function send(value: string, e?: FormEvent) {
    e?.preventDefault();
    if (!value.trim()) return;
    setText("");
    setBusy(true);
    const push = (m: Msg) => setLog((l) => ({ ...l, [user.id]: [...(l[user.id] || []), m] }));
    push({ from: "user", text: value, name: user.name });
    try {
      const r = await api.post("/api/teams/preview", { text: value });
      push({ from: "bot", text: r.reply?.text || "", name: "HR Autopilot", reply: r.reply });
    } catch (err: any) {
      push({ from: "bot", text: `Something went wrong: ${err.message}`, name: "HR Autopilot" });
    } finally { setBusy(false); }
  }

  const people: any[] = linked?.people || [];

  return (
    <>
      <div className="page-head">
        <h1>{say("Teams preview")}</h1>
        <p>What people see when they message HR Autopilot in Microsoft Teams. Nothing is approved in Teams: cards only link back here.</p>
      </div>

      {linked && !linked.me_linked && (
        <div className="notice" style={{ marginBottom: 12 }}>
          Your account isn't linked to Teams, so the bot will say so. Switch to a linked person to try a real answer.
        </div>
      )}

      <div className="split">
        <section className="panel chat">
          <div className="row panel-pad" style={{ paddingBottom: 12, borderBottom: "1px solid var(--line)" }}>
            <MessageSquare size={18} /><b>Chat with HR Autopilot</b><span className="muted small">as</span>
            <select value={user.id} onChange={(e) => setUser(e.target.value)} aria-label="Person">
              {!people.some((p) => p.id === user.id) && <option value={user.id}>{user.name} (not linked)</option>}
              {people.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </select>
          </div>
          <div className="log">
            <div className="suggest" style={{ padding: 0, border: 0 }}>
              {SUGGESTIONS.map((s) => <button key={s} onClick={() => send(s)} disabled={busy}>{s}</button>)}
            </div>
            {msgs.length === 0 && <p className="small muted">Pick a suggestion or type a message. Try "approve my leave" to see the refusal.</p>}
            {msgs.map((m, i) => (
              <div key={i} className={`msg ${m.from}`}>
                <div className="av">{m.from === "bot" ? "HR" : m.name.split(" ").map((x) => x[0]).join("")}</div>
                <div>
                  <div className="who">{m.name}</div>
                  <div className="body">{m.text}</div>
                  {(m.reply?.attachments || []).map((a: any, j: number) => <AdaptiveCard key={j} card={a.content} />)}
                </div>
              </div>
            ))}
            <div ref={end} />
          </div>
          <form onSubmit={(e) => send(text, e)}>
            <input value={text} onChange={(e) => setText(e.target.value)} placeholder={`Message HR Autopilot as ${user.name}`} aria-label="Message" />
            <button className="btn primary" disabled={busy}>Send</button>
          </form>
        </section>

        <section className="panel panel-pad">
          <div className="row" style={{ justifyContent: "space-between" }}>
            <h3 className="t">Cards waiting in Teams</h3>
            {linked?.may_preview_others && (
              <select value={cardsFor} onChange={(e) => setCardsFor(e.target.value)} aria-label="Whose cards">
                <option value={user.id}>Mine</option>
                {people.filter((p) => p.id !== user.id).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
              </select>
            )}
          </div>
          <p className="small muted">One card per item waiting for this person. Cards are built but not sent from this demo.</p>
          {cardsError && <div className="refusal">{cardsError}</div>}
          {cards && !cards.linked && <p className="small muted">{cards.user.name} isn't linked to Teams, so no cards would be sent.</p>}
          {cards && cards.linked && cards.cards.length === 0 && <p className="small muted">Nothing is waiting for {cards.user.name}. Cards appear here when an approval or task is addressed to them.</p>}
          <div className="stack">
            {(cards?.cards || []).slice(0, 8).map((c: any) => <AdaptiveCard key={c.queue_id} card={c.card} />)}
          </div>
          {cards?.cards?.length > 8 && <p className="small muted">and {cards.cards.length - 8} more.</p>}
        </section>
      </div>
    </>
  );
}
