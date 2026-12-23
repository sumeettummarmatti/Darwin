import { FormEvent, ReactNode, useEffect, useRef, useState } from "react";
import { Activity, Award, BookOpen, Bot, Calendar, CalendarClock, CalendarDays, CircleHelp, Clock3, LayoutGrid, LifeBuoy, MessageSquareText, MoreHorizontal, Palmtree, ReceiptText, SendHorizontal, Sparkles, Users, UserSearch, Wallet } from "lucide-react";
import { api } from "../api";
import { useApp } from "../context";
import { Card, ChatCard, PolicyList } from "./ChatCards";
import { ActivityPanel, CalendarPanel, ChannelsPanel, TeamsSearch } from "./TeamsPanels";

// One conversation with the HR Autopilot assistant. The Chat page shows it plain; the Teams page puts it inside a
// Microsoft Teams window, the way it looks once the app is pinned there.

/** A button under a reply: it says something for the person, sends their own words to a named team, or opens a page. */
export type Choice = { label: string; say?: string; send_to?: string; anonymous?: boolean; route?: string; close?: string };
export type Answer = { text?: string; card?: Card; extra?: ReactNode; choices?: Choice[]; about?: string };
export type Said = Answer & { from: "me" | "bot"; at: string };
type Tab = "chat" | "policies" | "waiting" | "about" | "activity" | "teams" | "calendar";
/** What the Teams window needs besides the chat: the person's news and earlier messages, and the pages they may open. */
export type TeamsSide = { feed: any; seen: () => void; clear: () => void; pages: { id: string; label: string }[] };

// `card` opens a card; `say` is sent as a message, exactly as if it had been typed.
const SUGGESTIONS: { label: string; icon: any; card?: string; say?: string }[] = [
  { label: "Apply for leave", icon: Palmtree, card: "leave" },
  { label: "Check my leave balance", icon: Wallet, say: "How many casual leaves do I have?" },
  { label: "See my notice period", icon: CalendarClock, say: "How long is my notice period?" },
  { label: "Check in or out", icon: Clock3, card: "checkin" },
  { label: "Claim an expense", icon: ReceiptText, card: "expense" },
  { label: "See my payslip", icon: Wallet, card: "payslip" },
  { label: "Correct my attendance", icon: CalendarClock, card: "attendance" },
  { label: "Thank a colleague", icon: Award, card: "thanks" },
  { label: "See the holiday list", icon: CalendarDays, card: "holidays" },
  { label: "Find a colleague", icon: UserSearch, card: "profile" },
  { label: "Raise a ticket", icon: LifeBuoy, card: "ticket" },
  { label: "Read company policies", icon: BookOpen, card: "policies" },
];

const initials = (name: string) => name.split(" ").map((w) => w[0]).slice(0, 2).join("");
const clock = () => new Date().toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit" });

function Message({ who, bot, at, children }: { who: string; bot?: boolean; at: string; children: ReactNode }) {
  return (
    <article className={`said ${bot ? "bot" : "me"}`}>
      <span className="face" aria-hidden>{bot ? <Bot size={18} /> : initials(who)}<i /></span>
      <div className="said-body"><header><b>{who}</b><time>{at}</time></header>{children}</div>
    </article>
  );
}

const RAIL: { label: string; icon: any; tab: Tab }[] = [
  { label: "Activity", icon: Activity, tab: "activity" }, { label: "Chat", icon: MessageSquareText, tab: "chat" },
  { label: "Teams", icon: Users, tab: "teams" }, { label: "Calendar", icon: Calendar, tab: "calendar" },
];
const past = (iso: string) => new Date(iso).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });
const asNews = (a: any): Said => ({ from: "bot", at: past(a.at), text: a.text, choices: [{ label: "Open", route: a.page }] });

export function ChatWindow({ name, ask, examples = [], waiting, picker, teams = false, note, side }: {
  name: string; ask: (text: string, sendTo?: string, anonymous?: boolean) => Promise<Answer>; examples?: string[]; waiting?: { count: number; body: ReactNode };
  picker?: ReactNode; teams?: boolean; note?: string; side?: TeamsSide;
}) {
  const { go } = useApp();
  const [tab, setTab] = useState<Tab>("chat");
  const [log, setLog] = useState<Said[]>([]);
  const [opened] = useState(clock);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [menu, setMenu] = useState(false);
  const [policies, setPolicies] = useState<any>(null);
  const lines = useRef<HTMLDivElement>(null);
  const talked = useRef(false);
  const first = name.split(" ")[0];
  const add = (...said: Omit<Said, "at">[]) => { talked.current = true; setLog((l) => [...l, ...said.map((s) => ({ ...s, at: clock() }))]); };

  // Earlier messages come back when the window opens. After that, news arrives as a message while the person is here.
  const told = useRef<Set<string> | null>(null);
  useEffect(() => {
    if (!side?.feed) return;
    const news = side.feed.activity.filter((a: any) => a.kind !== "waiting");
    if (!told.current) {
      told.current = new Set(news.map((a: any) => a.id));
      const old = [...side.feed.history.map((h: any) => ({ at: h.at, said: [{ from: "me", at: past(h.at), text: h.said }, ...(h.reply ? [{ from: "bot", at: past(h.at), text: h.reply }] : [])] })),
        ...news.slice(0, 5).map((a: any) => ({ at: a.at, said: [asNews(a)] }))].sort((a, b) => a.at.localeCompare(b.at)).flatMap((x) => x.said) as Said[];
      setLog((l) => [...old, ...l]); if (old.length) talked.current = true;
      return;
    }
    const fresh = news.filter((a: any) => !told.current!.has(a.id));
    fresh.forEach((a: any) => told.current!.add(a.id));
    if (fresh.length) { talked.current = true; setLog((l) => [...l, ...fresh.map(asNews)]); }
  }, [side?.feed]);
  const show = (t: Tab) => { setTab(t); if (t === "activity") side?.seen(); };

  // Follow the conversation to its end. A card grows after it opens, so this watches the size, not the number of messages.
  useEffect(() => {
    const body = lines.current;
    if (!body) return;
    const follow = new ResizeObserver(() => { if (talked.current) body.parentElement!.scrollTop = body.scrollHeight; });
    follow.observe(body);
    return () => follow.disconnect();
  }, [tab]);
  useEffect(() => { if (tab === "policies" && !policies) api.get("/api/handbook").then(setPolicies).catch(() => setPolicies({ policies: [] })); }, [tab, policies]);

  async function send(value: string, e?: FormEvent, sendTo?: string, shown?: string, anonymous?: boolean) {
    e?.preventDefault();
    if (!value.trim() || busy) return;
    setText(""); setMenu(false); setTab("chat"); setBusy(true);
    add({ from: "me", text: shown || value });
    try { add({ from: "bot", about: value, ...(await ask(value, sendTo, anonymous)) }); }
    catch (err: any) { add({ from: "bot", text: `That did not go through: ${err.message}` }); }
    finally { setBusy(false); }
  }
  const choose = (c: Choice, about: string) => {
    if (c.route) return go(c.route);
    if (c.close) return add({ from: "me", text: c.label }, { from: "bot", text: c.close });
    return c.send_to ? send(about, undefined, c.send_to, c.label, c.anonymous) : send(c.say!, undefined, undefined, c.label);
  };
  const open = (s: (typeof SUGGESTIONS)[number]) => {
    if (s.say) return send(s.say);
    setMenu(false); setTab("chat");
    add({ from: "me", text: s.label }, { from: "bot", card: { kind: s.card! } });
  };
  const tabs: [Tab, string][] = [["chat", "Chat"], ["policies", "HR policies"], ...(waiting ? [["waiting", "Waiting for you"] as [Tab, string]] : []), ["about", "About"]];

  return (
    <section className={`convo ${teams ? "in-teams" : ""}`} aria-label={teams ? "HR Autopilot in Microsoft Teams" : "Chat with HR Autopilot"}>
      {teams && <div className="teams-bar"><LayoutGrid size={18} aria-hidden /><b>Microsoft Teams</b>
        <TeamsSearch pages={side?.pages || []} /><span className="teams-me" title={name}>{initials(name)}<i /></span></div>}
      {teams && <nav className="teams-rail" aria-label="Microsoft Teams">
        {RAIL.map((r) => { const n = r.tab === "activity" ? side?.feed?.unread : 0, on = tab === r.tab || (r.tab === "chat" && ["policies", "waiting", "about"].includes(tab));
          return <button key={r.label} className={on ? "on" : ""} aria-current={on || undefined} onClick={() => show(r.tab)}><r.icon size={20} aria-hidden /><span>{r.label}</span>{!!n && <em aria-label={`${n} new`}>{n}</em>}</button>; })}
        <button onClick={() => go("apps")}><LayoutGrid size={20} aria-hidden /><span>Apps</span></button>
        <button className="last" onClick={() => setTab("about")}><CircleHelp size={20} aria-hidden /><span>Help</span></button>
      </nav>}
      <div className="convo-main">
        <header className="convo-head"><span className="convo-logo" aria-hidden><Bot size={20} /></span><h2>HR Autopilot</h2>
          <div className="convo-tabs" role="tablist">{tabs.map(([id, label]) => <button key={id} role="tab" aria-selected={tab === id} onClick={() => setTab(id)}>{label}{id === "waiting" && !!waiting?.count && <em>{waiting.count}</em>}</button>)}</div>
          {picker}
        </header>

        {tab === "chat" && <div className="convo-log" role="log" aria-live="polite"><div ref={lines}>
          <Message who="HR Autopilot" bot at={opened}>
            <p>Hello {first}. Ask me anything about HR in your own words, or start with one of these.</p>
            <div className="chat-card start"><h3>What would you like to do?</h3><div className="card-actions">{SUGGESTIONS.map((s) => <button key={s.label} onClick={() => open(s)}>{s.label}</button>)}</div>
              {examples.length > 0 && <><div className="card-label">Or try saying</div><div className="card-says">{examples.map((s) => <button key={s} disabled={busy} onClick={() => send(s)}>{s}</button>)}</div></>}</div>
          </Message>
          {log.map((m, i) => (
            <Message key={i} who={m.from === "bot" ? "HR Autopilot" : name} bot={m.from === "bot"} at={m.at}>
              {m.text && <p>{m.text}</p>}
              {m.card?.kind === "menu" ? <div className="chat-card"><div className="card-actions">{SUGGESTIONS.map((s) => <button key={s.label} onClick={() => open(s)}>{s.label}</button>)}</div></div>
                : m.card && <ChatCard card={m.card} onDone={(said) => add({ from: "bot", text: said })} />}
              {!!m.choices?.length && <div className="chat-card"><div className="card-actions">{m.choices.map((c) => <button key={c.label} disabled={!c.route && (busy || i !== log.length - 1)} onClick={() => choose(c, m.about || "")}>{c.label}</button>)}</div></div>}
              {m.extra}
            </Message>))}
          {busy && <Message who="HR Autopilot" bot at={clock()}><p className="typing" aria-label="Working on it"><i /><i /><i /></p></Message>}
        </div></div>}
        {tab === "activity" && <div className="convo-page"><ActivityPanel feed={side?.feed} /></div>}
        {tab === "teams" && <div className="convo-page"><ChannelsPanel /></div>}
        {tab === "calendar" && <div className="convo-page"><CalendarPanel /></div>}
        {tab === "policies" && <div className="convo-page"><h3>HR policies</h3><p>Read them here, and sign the ones that need your name.</p>{policies ? policies.policies.length ? <div className="chat-card wide"><PolicyList data={policies} /></div> : <p className="muted">There are no policies for you yet.</p> : <p className="muted">One moment…</p>}</div>}
        {tab === "waiting" && <div className="convo-page">{waiting?.body}</div>}
        {tab === "about" && <div className="convo-page about"><h3>About HR Autopilot</h3>
          <p>An assistant for everyday HR: leave, attendance, thanks, tickets, people and policies. It answers from your own record and the company's written rules, and says which rule it used.</p>
          <ul><li>It never approves, rejects or rates anybody. Those open in HR Autopilot, where the person deciding sees everything and gets a receipt.</li>
            <li>A complaint goes straight to the right person. It is not read, summarised or judged on the way.</li>
            <li>Names and numbers are hidden before any AI model sees a question.</li>{note && <li>{note}</li>}</ul>{side && <><p>Your messages here are kept so you can come back to them. Anything that could be private is not kept.</p><div className="card-actions"><button onClick={() => { side.clear(); setLog([]); setTab("chat"); }}>Clear my conversation</button></div></>}</div>}

        {tab === "chat" && <form className="composer" onSubmit={(e) => send(text, e)}>
          {menu && <div className="suggestions" role="menu" aria-label="Suggestions"><b>Suggestions</b>{SUGGESTIONS.map((s) => <button type="button" role="menuitem" key={s.label} onClick={() => open(s)}><s.icon size={17} aria-hidden />{s.label}</button>)}</div>}
          <input value={text} onChange={(e) => setText(e.target.value)} onKeyDown={(e) => { if (e.key === "Escape") setMenu(false); }} placeholder="Type a new message" aria-label="Message" autoComplete="off" />
          <div className="composer-tools">
            <button type="button" aria-expanded={menu} title="Suggestions" aria-label="Suggestions" onClick={() => setMenu(!menu)}><Sparkles size={18} aria-hidden /></button>
            {SUGGESTIONS.filter((s) => s.card).map((s) => <button type="button" className="extra" key={s.label} title={s.label} aria-label={s.label} onClick={() => open(s)}><s.icon size={18} aria-hidden /></button>)}
            <button type="button" className="less" title="More" aria-label="More suggestions" onClick={() => setMenu(!menu)}><MoreHorizontal size={18} aria-hidden /></button>
            <span /><button className="go" disabled={busy || !text.trim()} title="Send" aria-label="Send"><SendHorizontal size={19} aria-hidden /></button>
          </div>
        </form>}
      </div>
    </section>
  );
}
