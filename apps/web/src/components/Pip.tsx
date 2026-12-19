import { useEffect, useRef, useState } from "react";
import { ArrowUp, X } from "lucide-react";
import { FEATURES, askFeatures } from "../features";

// Pip, a small paper plane that takes people to the right page. It matches words against the list in features.ts:
// no AI, no cost, and it can only name pages this person is allowed to open. Nothing typed here leaves the browser.
type Page = { id: string; label: string };
type Line = { from: "pip" | "you"; text: string; pages?: Page[]; toChat?: boolean };

const TOUR = ["home", "inbox", "attendance", "leave", "pay", "tickets", "together"];
const HELLO: Line = { from: "pip", text: "Hi, I'm Pip. Tell me what you want to do and I'll take you there." };
const IDEAS = ["I need a day off", "Claim a taxi bill", "My laptop is broken"];

export function Pip({ pages, page, waiting, go }: { pages: Page[]; page: string; waiting: number; go: (id: string) => void }) {
  const [open, setOpen] = useState(false);
  const [flying, setFlying] = useState(false);
  const [lines, setLines] = useState<Line[]>([HELLO]);
  const [text, setText] = useState("");
  const [stop, setStop] = useState<number | null>(null);              // where we are in the tour
  const box = useRef<HTMLDivElement>(null), field = useRef<HTMLInputElement>(null), button = useRef<HTMLButtonElement>(null);
  const tour = TOUR.map((id) => pages.find((p) => p.id === id)).filter(Boolean) as Page[];
  const say = (...more: Line[]) => setLines((old) => [...old, ...more].slice(-30));

  useEffect(() => { box.current?.scrollTo(0, box.current.scrollHeight); }, [lines, open, stop]);
  useEffect(() => { if (open) field.current?.focus(); }, [open]);
  const close = () => { setOpen(false); setStop(null); button.current?.focus(); };

  function fly(to: Page) {
    go(to.id);
    setFlying(true);
    window.setTimeout(() => setFlying(false), 900);
  }
  function take(to: Page) { fly(to); say({ from: "pip", text: `Here is ${to.label}. ${FEATURES[to.id]?.about || ""}.` }); }
  function ask(question: string) {
    const q = question.trim();
    if (!q) return;
    setText("");
    setStop(null);
    const found = askFeatures(pages, q).slice(0, 3);
    say({ from: "you", text: q }, found.length ? { from: "pip", text: found.length === 1 ? "I think this is the one." : "One of these should help.", pages: found }
      : { from: "pip", text: "I don't know a page for that. The chat can answer questions about HR rules.", toChat: pages.some((p) => p.id === "chat") });
  }
  function step(n: number) {
    if (n >= tour.length) { setStop(null); say({ from: "pip", text: "That's the round trip. Call me when you need a lift." }); return; }
    setStop(n);
    take(tour[n]);
  }

  return (
    <div className={`pip ${open ? "open" : ""} no-print`}>
      {open && (
        <section className="pip-box" role="dialog" aria-label="Pip, your guide" onKeyDown={(e) => e.key === "Escape" && close()}>
          <header><b>Pip</b><span className="small">knows every page you can open</span><button aria-label="Close Pip" onClick={close}><X size={16} /></button></header>
          <div ref={box} className="pip-lines" aria-live="polite">
            {lines.map((l, i) => <div key={i} className={`pip-line ${l.from === "you" ? "you" : ""}`}>{l.text}
              {l.pages?.map((p) => <button key={p.id} className="pip-page" onClick={() => take(p)}><b>{p.label}</b><span>{FEATURES[p.id]?.about}</span></button>)}
              {l.toChat && <button className="pip-page" onClick={() => fly({ id: "chat", label: "Chat" })}><b>Open Chat</b></button>}</div>)}
            {lines.length === 1 && <div className="pip-ideas">{waiting > 0 && pages.some((p) => p.id === "inbox") && <button onClick={() => take({ id: "inbox", label: "Approvals" })}>{waiting} {waiting === 1 ? "decision is" : "decisions are"} waiting for you</button>}
              {IDEAS.map((i) => <button key={i} onClick={() => ask(i)}>{i}</button>)}<button onClick={() => step(0)}>Show me around</button></div>}
            {stop !== null && <div className="pip-ideas"><button onClick={() => step(stop + 1)}>{stop + 1 < tour.length ? `Next: ${tour[stop + 1].label}` : "Finish"}</button><button onClick={() => setStop(null)}>Stop here</button></div>}
          </div>
          <form onSubmit={(e) => { e.preventDefault(); ask(text); }}><input ref={field} aria-label="Where do you want to go?" placeholder="What do you want to do?" value={text} maxLength={120} onChange={(e) => setText(e.target.value)} /><button aria-label="Ask Pip" disabled={!text.trim()}><ArrowUp size={16} /></button></form>
        </section>)}
      <button ref={button} className={`pip-button ${flying ? "flying" : ""}`} aria-expanded={open} aria-label={open ? "Close Pip" : "Ask Pip where to find something"} title={FEATURES[page]?.about} onClick={() => (open ? close() : setOpen(true))}><Plane /></button>
    </div>
  );
}

/** Pip's face: a folded paper plane with two eyes and a small smile. Drawn for this product. */
function Plane() {
  return (
    <svg viewBox="0 0 64 64" width="52" height="52" aria-hidden>
      <path d="M5 32 59 8 47 55 30 43Z" fill="#fff" />
      <path d="M59 8 30 43 24 57 21 38Z" fill="#cfe1ea" />
      <path d="M5 32 59 8 21 38Z" fill="#f1f6f9" />
      <g className="pip-eyes" fill="#1a2038"><ellipse cx="36" cy="32" rx="2.6" ry="3.4" /><ellipse cx="45" cy="30" rx="2.6" ry="3.4" /></g>
      <path d="M38 39q4 3 8-1" fill="none" stroke="#1a2038" strokeWidth="2" strokeLinecap="round" />
      <circle cx="33" cy="38" r="2.4" fill="#f3b7ae" /><circle cx="49" cy="35" r="2.4" fill="#f3b7ae" />
    </svg>
  );
}
