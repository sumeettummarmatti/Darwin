import { FormEvent, useEffect, useState } from "react";
import { Bell, CalendarDays, CheckCircle2, ChevronLeft, ChevronRight, Hash, LifeBuoy, Search, ThumbsUp, XCircle } from "lucide-react";
import { api } from "../api";
import { useApp } from "../context";
import { findFeatures } from "../features";

// The other parts of the Teams window. Each one shows records HR Autopilot already has, and opens the page behind it.

const when = (iso: string) => new Date(iso).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });
const ICONS: Record<string, any> = { waiting: Bell, ticket: LifeBuoy, decided: CheckCircle2 };

export function ActivityPanel({ feed }: { feed: any }) {
  const { go } = useApp();
  if (!feed) return <p className="muted">One moment…</p>;
  return (
    <><h3>Activity</h3>
      {!feed.activity.length && <p>Nothing yet. You'll see it here when somebody decides a request of yours, answers a ticket, or needs you.</p>}
      <div className="team-list">{feed.activity.map((a: any) => {
        const Icon = a.ok ? ICONS[a.kind] : XCircle;
        return <button key={a.id} className={a.new ? "new" : ""} onClick={() => go(a.page)}><Icon size={18} aria-hidden /><span><b>{a.kind === "waiting" ? `Waiting for you: ${a.text}` : a.text}</b><small>{when(a.at)}</small></span></button>;
      })}</div></>
  );
}

/** Company news and the person's groups, as channels. The same posts and the same rules as the Together page. */
export function ChannelsPanel() {
  const [data, setData] = useState<any>(null);
  const [channel, setChannel] = useState("");
  const [text, setText] = useState("");
  const [error, setError] = useState("");
  const [key, setKey] = useState(() => crypto.randomUUID());
  const load = () => api.get("/api/together").then(setData).catch((e: any) => setError(e.message));
  useEffect(() => { load(); const t = setInterval(load, 10000); return () => clearInterval(t); }, []);
  if (!data) return error ? <div className="refusal">{error}</div> : <p className="muted">One moment…</p>;
  const send = async (path: string, body: any) => { setError(""); try { await api.post(path, body); await load(); return true; } catch (e: any) { setError(e.message); return false; } };
  const group = data.groups.find((g: any) => g.id === channel);
  const posts = channel === "news" ? data.news : data.posts.filter((p: any) => (channel ? p.group === channel : !p.group));
  const submit = async (e: FormEvent) => { e.preventDefault(); if (await send("/api/together", { kind: "post", text, group: channel || undefined, idempotency_key: key })) { setText(""); setKey(crypto.randomUUID()); } };
  const channels = [["", "General"], ["news", "Company news"], ...data.groups.map((g: any) => [g.id, g.name])];
  return (
    <div className="team-channels">
      <nav aria-label="Channels">{channels.map(([id, name]: any) => <button key={id} className={channel === id ? "on" : ""} onClick={() => { setChannel(id); setError(""); }}><Hash size={15} aria-hidden /> {name}</button>)}</nav>
      <div><div className="row"><h3>{channels.find(([id]: any) => id === channel)?.[1]}</h3><span className="spacer" />{group && <button className="small" onClick={() => send(`/api/together/groups/${group.id}`, { join: !group.joined })}>{group.joined ? "Leave channel" : "Join channel"}</button>}</div>
        {group?.about && <p className="muted">{group.about}</p>}
        {error && <div className="refusal small" role="alert">{error}</div>}
        {!posts.length && <p className="muted">No posts here yet.</p>}
        {posts.map((p: any) => <article key={p.id} className="team-post"><header><b>{p.name}</b><time>{when(p.at)}</time></header><p>{p.text}</p>
          <button className={p.liked ? "on" : ""} aria-pressed={p.liked} onClick={() => send(`/api/together/${p.id}`, { what: "like" })}><ThumbsUp size={14} aria-hidden /> {p.likes || "Like"}</button>
          {p.comments.map((c: any, i: number) => <p key={c.id || i} className="team-reply"><b>{c.name}</b> {c.text}</p>)}<Reply send={(t, k) => send(`/api/together/${p.id}`, { what: "comment", text: t, idempotency_key: k })} /></article>)}
        {channel === "news" ? <p className="muted small">Only HR and leaders post news.</p> : (!group || group.joined) && <form className="team-write" onSubmit={submit}><input value={text} onChange={(e) => setText(e.target.value)} aria-label="New post" placeholder="Start a post" /><button disabled={!text.trim()}>Post</button></form>}
      </div></div>
  );
}

function Reply({ send }: { send: (text: string, key: string) => Promise<boolean> }) {
  const [text, setText] = useState("");
  const [key, setKey] = useState(() => crypto.randomUUID());
  return <form className="team-write" onSubmit={async (e) => { e.preventDefault(); if (text.trim() && await send(text, key)) { setText(""); setKey(crypto.randomUUID()); } }}>
    <input value={text} onChange={(e) => setText(e.target.value)} aria-label="Reply" placeholder="Reply" /></form>;
}

const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const plus = (day: string, n: number) => { const d = new Date(`${day}T12:00:00`); d.setDate(d.getDate() + n); return iso(d); };

/** One week: leave, holidays, one-to-ones and interviews, read from the pages that own them. */
export function CalendarPanel() {
  const { go } = useApp();
  const [events, setEvents] = useState<any[] | null>(null);
  const [today, setToday] = useState("");
  const [monday, setMonday] = useState("");
  useEffect(() => {
    const read = (path: string) => api.get<any>(path).catch(() => null);      // a page this person does not have adds nothing
    Promise.all([read("/api/leave"), read("/api/one-to-ones"), read("/api/recruitment/interviews")]).then(([leave, talks, panels]) => {
      const now = leave?.today || iso(new Date()), day = (new Date(`${now}T12:00:00`).getDay() + 6) % 7;
      setToday(now); setMonday(plus(now, -day));
      setEvents([
        ...(leave?.holidays || []).filter((h: any) => h.kind === "fixed" || h.mine).map((h: any) => ({ from: h.day, to: h.day, title: h.name, tone: "holiday", page: "leave" })),
        ...(leave?.bookings || []).filter((b: any) => !["cancelled", "rejected", "turned_down"].includes(b.state)).map((b: any) => ({ from: b.start, to: b.end, title: `${b.label || "Leave"}${b.state === "waiting" ? " (waiting)" : ""}`, tone: "leave", page: "leave" })),
        ...[...(talks?.planned || []), ...(talks?.held || [])].map((t: any) => ({ from: t.day, to: t.day, time: t.time, title: `One-to-one with ${t.with}`, tone: "talk", page: "one-to-ones" })),
        ...(panels?.interviews || []).filter((i: any) => i.start).map((i: any) => ({ from: i.start.slice(0, 10), to: i.start.slice(0, 10), time: i.start.slice(11, 16), title: `Interview: ${i.candidate}`, tone: "talk", page: "interviews" })),
      ].sort((a, b) => (a.time || "").localeCompare(b.time || "")));
    });
  }, []);
  if (!events) return <p className="muted">One moment…</p>;
  const days = [0, 1, 2, 3, 4, 5, 6].map((n) => plus(monday, n));
  const show = (d: string, o: any) => new Date(`${d}T12:00:00`).toLocaleDateString("en-IN", o);
  return (
    <><div className="row"><h3>{show(days[0], { day: "numeric", month: "short" })} to {show(days[6], { day: "numeric", month: "short", year: "numeric" })}</h3><span className="spacer" />
      <button aria-label="Earlier week" onClick={() => setMonday(plus(monday, -7))}><ChevronLeft size={16} /></button><button aria-label="Later week" onClick={() => setMonday(plus(monday, 7))}><ChevronRight size={16} /></button></div>
      <div className="team-week">{days.map((d) => <section key={d} className={d === today ? "today" : ""}><h4>{show(d, { weekday: "short", day: "numeric" })}</h4>
        {events.filter((e) => e.from <= d && d <= e.to).map((e, i) => <button key={i} className={e.tone} onClick={() => go(e.page)}>{e.time && <small>{e.time}</small>}{e.title}</button>)}</section>)}</div>
      <p className="muted small"><CalendarDays size={14} aria-hidden /> Your leave, holidays, one-to-ones and interviews. Meetings from Outlook are not part of HR Autopilot.</p></>
  );
}

/** Finds people and pages. Only pages this person may open are offered. */
export function TeamsSearch({ pages }: { pages: { id: string; label: string }[] }) {
  const { go } = useApp();
  const [query, setQuery] = useState("");
  const [people, setPeople] = useState<any[]>([]);
  useEffect(() => {
    if (query.trim().length < 2) { setPeople([]); return; }
    let current = true;
    const t = setTimeout(() => api.get<any>(`/api/org/people?q=${encodeURIComponent(query.trim())}`).then((r) => { if (current) setPeople(r.people.slice(0, 5)); }).catch(() => {}), 200);
    return () => { current = false; clearTimeout(t); };
  }, [query]);
  const hits = query.trim() ? findFeatures(pages, query).slice(0, 4) : [];
  const open = (route: string) => { setQuery(""); go(route); };
  return (
    <div className="teams-search"><Search size={15} aria-hidden /><input value={query} aria-label="Search Teams" placeholder="Search people and pages" onChange={(e) => setQuery(e.target.value)} onKeyDown={(e) => { if (e.key === "Escape") setQuery(""); }} />
      {query.trim() && <div className="teams-hits">{people.map((p) => <button key={p.id} onClick={() => open(`people/${p.id}`)}><b>{p.display_name}</b><small>{p.title}</small></button>)}
        {hits.map((h) => <button key={h.id} onClick={() => open(h.id)}><b>{h.label}</b><small>Page</small></button>)}{!people.length && !hits.length && <p>Nothing found.</p>}</div>}</div>
  );
}
