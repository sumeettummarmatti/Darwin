import { t as say } from "../languages";
import { useState } from "react";
import { Activity, Bookmark, CalendarDays, Ellipsis, Flag, HandHeart, Heart, ImagePlus, Megaphone, Newspaper, Pin, UserCheck, Users } from "lucide-react";
import { api } from "../api";
import { smallPhoto } from "../files";
import { useApp } from "../context";
import { usePoll } from "../hooks";

// Together: the company feed, with thanks to colleagues beside it. The server sets the limits and hides small poll results.
const newKey = () => `tg-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
const nice = (d: string) => new Date(d.length > 10 ? d : `${d}T00:00:00`).toLocaleDateString("en-IN", { day: "numeric", month: "long" });
const HINT: Record<string, string> = { post: "Share something with your colleagues", poll: "Ask a question", event: "What is happening, and where?", news: "What should everyone know?" };

export default function Together() {
  const { toast, user, go } = useApp();
  const [data, reload, error] = usePoll<any>("/api/together", 6000);
  const [group, setGroup] = useState("");
  const [show, setShow] = useState("all");
  const [kind, setKind] = useState("");
  const [idea, setIdea] = useState("");
  const wish = (text: string) => { setGroup(""); setIdea(text); window.scrollTo({ top: 0, behavior: "smooth" }); };
  if (error) return <div className="refusal">{error}</div>;
  if (!data) return <div className="empty">Loading the feed…</div>;
  const send = async (path: string, body: any) => { try { await api.post(path, body); reload(); return ""; } catch (e: any) { return e.message as string; } };
  const open = data.groups.find((g: any) => g.id === group && g.joined);
  const views = [{ id: "all", label: "All posts", icon: Newspaper, has: () => true }, { id: "mine", label: "My activity", icon: Activity, has: (p: any) => p.touched }, { id: "saved", label: "Saved posts", icon: Bookmark, has: (p: any) => p.saved }, { id: "following", label: "Following", icon: UserCheck, has: (p: any) => p.followed },
    { id: "scheduled", label: "Scheduled", icon: CalendarDays, has: (p: any) => !!p.goes_out }, ...(data.can_announce ? [{ id: "reported", label: "Reported posts", icon: Flag, has: (p: any) => p.reports.length > 0 }] : [])];
  const view = views.find((v) => v.id === show)!;
  const posts = data.posts.filter((p: any) => (!open || p.group === group) && view.has(p) && (!kind || p.kind === kind || (kind === "photo" && p.photo)));
  const quick = async (id: string, body: any) => { const problem = await send(`/api/together/${id}`, body); if (problem) toast(problem); };
  return (
    <>
      <div className="page-head"><h1>{say("Together")}</h1><p>News, questions and thanks from around the company.</p></div>
      {data.news.map((n: any) => <section key={n.id} className="feed-news"><Megaphone size={20} aria-hidden /><div><b>{n.text}</b><div className="small">{n.name}, {nice(n.at)}</div></div>{n.can_remove && <button className="btn small ghost" onClick={() => quick(n.id, { what: "remove" })}>Take down</button>}</section>)}
      <div className="feed three">
        <div className="feed-left"><section className="panel panel-pad feed-me"><i aria-hidden>{user.name.split(" ").map((w) => w[0]).slice(0, 2).join("")}</i><b>{user.name}</b>
            <div className="row"><button className="btn small ghost" onClick={() => go("awards")}><HandHeart size={15} aria-hidden /> {data.received.length} {data.received.length === 1 ? "thank-you" : "thanks"}</button></div>
            <nav aria-label="Which posts">{views.map((v) => <button key={v.id} aria-current={show === v.id && !group} onClick={() => { setShow(v.id); setGroup(""); }}><v.icon size={17} aria-hidden /><span>{v.label}</span>{v.id !== "all" && <span className="small muted">{data.posts.filter(v.has).length}</span>}</button>)}</nav></section>
          <Groups data={data} send={send} open={group} setOpen={(g) => { setGroup(g); setShow("all"); }} /></div>
        <div>{open && <div className="row feed-open"><Users size={18} aria-hidden /><div><b>{open.name}</b><div className="small muted">{open.about}</div></div><span className="spacer" /><button className="btn small" onClick={() => setGroup("")}>Back to everything</button></div>}
          <Write key={group + idea} first={idea} data={data} send={send} group={open} /><div className="row feed-kinds" role="group" aria-label="Kind of post">{[["", "Everything"], ["post", "Posts"], ["photo", "Photos"], ["poll", "Polls"], ["event", "Events"], ["thanks", "Thanks"]].map(([id, label]) => <button key={id} className="btn small ghost" aria-pressed={kind === id} onClick={() => setKind(id)}>{label}</button>)}</div>{posts.length ? posts.map((p: any) => <Post key={p.id} reasons={data.report_reasons} p={p} quick={quick} send={send} group={!open && data.groups.find((g: any) => g.id === p.group)?.name} />) : <div className="empty">Nothing here yet. Say hello.</div>}</div>
        <aside><Thank data={data} send={send} />
          {data.received.length > 0 && <section className="panel panel-pad"><h2>Thanks you received</h2>{data.received.slice(0, 4).map((r: any, i: number) => <p key={i} className="feed-got"><b>{r.for}</b>{r.text}<span className="small muted">{r.name}, {nice(r.at)}</span></p>)}</section>}
          {data.joiners.length > 0 && <section className="panel panel-pad"><h2>New here</h2>{data.joiners.map((j: any) => <div key={j.name} className="feed-wish"><span><b>{j.name}</b><span className="small muted">Started {nice(j.day)}</span></span><button className="btn small" onClick={() => wish(`Welcome to the team, ${j.name}!`)}>Welcome them</button></div>)}</section>}
          {data.moments.length > 0 && <section className="panel panel-pad"><h2>This week</h2>{data.moments.map((m: any) => <div key={m.name} className="feed-wish"><span><b>{m.name}</b><span className="small muted">{m.years} {m.years === 1 ? "year" : "years"} here on {nice(m.day)}</span></span><button className="btn small" onClick={() => wish(`Congratulations on ${m.years} ${m.years === 1 ? "year" : "years"} with us, ${m.name}!`)}>Congratulate</button></div>)}</section>}</aside>
      </div>
    </>
  );
}

function Groups({ data, send, open, setOpen }: { data: any; send: (p: string, b: any) => Promise<string>; open: string; setOpen: (g: string) => void }) {
  const [form, setForm] = useState<{ name: string; about: string } | null>(null);
  const [error, setError] = useState("");
  const start = async () => { const problem = await send("/api/together/groups", form); setError(problem); if (!problem) setForm(null); };
  const join = (g: any, yes: boolean) => { send(`/api/together/groups/${g.id}`, { join: yes }); if (!yes && open === g.id) setOpen(""); };
  return <section className="panel panel-pad stack time-fix"><h2>Groups</h2>
    {data.groups.map((g: any) => <div key={g.id} className="row feed-group">{g.joined ? <button className="feed-group-name" aria-current={open === g.id} onClick={() => setOpen(g.id)}>{g.name}</button> : <b>{g.name}</b>}<span className="spacer" /><button className="btn small ghost" onClick={() => join(g, !g.joined)} aria-label={`${g.joined ? "Leave" : "Join"} ${g.name}`}>{g.joined ? "Leave" : "Join"}</button><div className="small muted">{g.people} {g.people === 1 ? "person" : "people"}. {g.about}</div></div>)}
    {form ? <><label>Name<input maxLength={40} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></label><label>What it is for<input maxLength={200} value={form.about} onChange={(e) => setForm({ ...form, about: e.target.value })} /></label>{error && <div className="refusal small">{error}</div>}<div className="row"><button className="btn small primary" disabled={!form.name.trim()} onClick={start}>Start the group</button><button className="btn small ghost" onClick={() => setForm(null)}>Cancel</button></div></>
      : <div><button className="btn small" onClick={() => setForm({ name: "", about: "" })}>Start a group</button></div>}</section>;
}

function Write({ data, send, group, first }: { first: string; data: any; send: (p: string, b: any) => Promise<string>; group?: any }) {
  const [photo, setPhoto] = useState<any>(null);
  const [says, setSays] = useState("");
  const pick = async (file?: File) => { if (!file) return; try { setPhoto(await smallPhoto(file)); setError(""); } catch { setError("That picture could not be read. Choose a PNG or JPEG."); } };
  const [starting, setStarting] = useState(false);
  const empty = { kind: "post", text: first, date: "", choices: ["", ""], only_department: false, goes_out: "" };
  const [form, setForm] = useState<any>(empty);
  const [key, setKey] = useState(newKey);
  const [error, setError] = useState("");
  const { go } = useApp();
  const submit = async () => { const problem = await send("/api/together", { ...form, group: group?.id, photo, photo_says: says, idempotency_key: key }); setError(problem); if (!problem) { setForm(empty); setPhoto(null); setSays(""); setKey(newKey()); } };
  return (
    <section className="panel panel-pad stack time-fix feed-write">
      <div className="row" role="group" aria-label="What to post">{Object.entries(data.kinds).filter(([id]) => !group || id !== "news").map(([id, label]) => <button key={id} className={`btn small ${form.kind === id ? "primary" : "ghost"}`} aria-pressed={form.kind === id} onClick={() => setForm({ ...form, kind: id })}>{label as string}</button>)}</div>
      {starting && <div className="feed-starters">{Object.entries(data.starters).map(([id, s]: any) => <button key={id} onClick={() => { setForm({ ...form, kind: s.kind, text: s.text }); }}><b>{s.label}</b><span>{data.kinds[s.kind]}</span></button>)}</div>}
      <textarea rows={2} maxLength={600} aria-label={HINT[form.kind]} placeholder={HINT[form.kind]} value={form.text} onChange={(e) => setForm({ ...form, text: e.target.value })} />
      {form.kind === "poll" && form.choices.map((c: string, i: number) => <input key={i} aria-label={`Choice ${i + 1}`} placeholder={`Choice ${i + 1}`} value={c} onChange={(e) => setForm({ ...form, choices: form.choices.map((x: string, j: number) => (j === i ? e.target.value : x)) })} />)}
      {form.kind === "poll" && form.choices.length < 5 && <div><button className="btn small ghost" onClick={() => setForm({ ...form, choices: [...form.choices, ""] })}>Add a choice</button></div>}
      {form.kind === "event" && <label>Date<input type="date" value={form.date} onChange={(e) => setForm({ ...form, date: e.target.value })} /></label>}
      {starting && <label>Send it later, on<input type="date" min={data.today} value={form.goes_out} onChange={(e) => setForm({ ...form, goes_out: e.target.value })} /></label>}
      {photo && <div className="feed-photo-new"><img src={`data:${photo.kind};base64,${photo.data}`} alt="" /><label>What the photo shows, for people who cannot see it<input maxLength={160} value={says} onChange={(e) => setSays(e.target.value)} /></label><button className="btn small ghost" onClick={() => setPhoto(null)}>Remove photo</button></div>}
      {error && <div className="refusal small">{error} {error.includes("Speak up") && <button className="btn small" onClick={() => go("grievance")}>Open Speak up</button>}</div>}
      <div className="row"><label className="btn small ghost feed-pick"><ImagePlus size={16} aria-hidden /> Photo<input type="file" aria-label="Add a photo" accept="image/png,image/jpeg" onChange={(e) => { pick(e.target.files?.[0]); e.target.value = ""; }} /></label><button className="btn small ghost" aria-expanded={starting} onClick={() => setStarting(!starting)}>Ideas and timing</button>{!group && form.kind !== "news" && data.department && <label className="pay-choice small"><input type="checkbox" checked={form.only_department} onChange={(e) => setForm({ ...form, only_department: e.target.checked })} />Only {data.department}</label>}<span className="spacer" /><button className="btn primary" disabled={!form.text.trim() || (!!photo && !says.trim())} onClick={submit}>{form.goes_out ? "Schedule" : "Post"}</button></div>
    </section>
  );
}

function Post({ p, quick, send, group, reasons }: { reasons: Record<string, string>; p: any; group?: string; quick: (id: string, b: any) => void; send: (p: string, b: any) => Promise<string> }) {
  const [text, setText] = useState<string | null>(null);
  const [all, setAll] = useState(false);
  const long = p.text.length > 280;
  const [key, setKey] = useState(newKey);
  const [error, setError] = useState("");
  const comment = async () => { const problem = await send(`/api/together/${p.id}`, { what: "comment", text, idempotency_key: key }); setError(problem); if (!problem) { setText(null); setKey(newKey()); } };
  return (
    <article className={`panel panel-pad feed-post ${p.kind}`}>
      {p.kind === "thanks" && <div className="feed-thanks"><HandHeart size={18} aria-hidden /><span><b>{p.name}</b> thanked <b>{p.to}</b>. {p.for}</span></div>}
      {p.kind !== "thanks" && <div className="small muted"><b>{p.name}</b>, {nice(p.at)}{p.only_department && ", only your department"}{group && `, in ${group}`}</div>}
      {(p.pinned || p.goes_out || p.reports.length > 0) && <div className="row small" style={{ flexWrap: "wrap" }}>{p.pinned && <span className="tag"><Pin size={13} aria-hidden /> Pinned by HR</span>}{p.goes_out && <span className="tag">Goes out on {nice(p.goes_out)}</span>}{p.reports.length > 0 && <><span className="tag warn">Reported {p.reports.length === 1 ? "once" : `${p.reports.length} times`}: {[...new Set(p.reports)].join(", ")}</span><button className="btn small" onClick={() => quick(p.id, { what: "keep" })}>Keep it up</button><button className="btn small" onClick={() => quick(p.id, { what: "remove" })}>Take it down</button></>}</div>}
      <p className="feed-text">{long && !all ? `${p.text.slice(0, 260).trimEnd()}…` : p.text}{long && <button className="feed-more" aria-expanded={all} onClick={() => setAll(!all)}>{all ? "See less" : "See more"}</button>}</p>
      {p.photo && <img className="feed-photo" src={`/api/together/${p.id}/photo`} alt={p.photo} loading="lazy" />}
      {p.kind === "event" && <div className="row"><span className="row"><CalendarDays size={16} aria-hidden /> {nice(p.date)}</span><span className="small muted">{p.going} going</span><button className={`btn small ${p.i_go ? "primary" : ""}`} aria-pressed={p.i_go} onClick={() => quick(p.id, { what: "going" })}>{p.i_go ? "You are going" : "I will be there"}</button></div>}
      {p.kind === "poll" && <div className="stack" style={{ gap: 6 }}>{p.choices.map((c: any) => (
        <button key={c.label} className={`feed-choice ${p.my_vote === c.label ? "mine" : ""}`} disabled={!!p.my_vote} onClick={() => quick(p.id, { what: "vote", choice: c.label })}><i style={{ width: p.my_vote && c.votes != null ? `${(100 * c.votes) / Math.max(p.votes, 1)}%` : 0 }} /><span>{c.label}</span>{p.my_vote && c.votes != null && <b>{c.votes}</b>}</button>))}
        <span className="small muted">{p.votes} {p.votes === 1 ? "vote" : "votes"}. {p.result_hidden ? "The result shows after three votes. " : ""}Nobody sees who chose what.</span></div>}
      {p.comments.map((c: any, i: number) => <p key={i} className="feed-comment"><b>{c.name}</b> {c.text}</p>)}
      <div className="row feed-actions"><button className="btn small ghost" aria-pressed={p.liked} aria-label={`Like, ${p.likes} so far`} onClick={() => quick(p.id, { what: "like" })}><Heart size={15} fill={p.liked ? "var(--seal)" : "none"} color={p.liked ? "var(--seal)" : "currentColor"} /> {p.likes || "Like"}</button>
        {text === null && <button className="btn small ghost" onClick={() => setText("")}>Comment</button>}<button className="btn small ghost" aria-pressed={p.saved} onClick={() => quick(p.id, { what: "save" })}><Bookmark size={15} fill={p.saved ? "currentColor" : "none"} /> {p.saved ? "Saved" : "Save"}</button><span className="spacer" /><details className="feed-menu"><summary aria-label={`More for ${p.name}'s post`}><Ellipsis size={18} aria-hidden /></summary><div>
          {!p.mine && <button onClick={() => quick(p.id, { what: "follow" })}>{p.followed ? `Stop following ${p.name}` : `Follow ${p.name}`}</button>}
          {p.can_pin && <button onClick={() => quick(p.id, { what: "pin" })}>{p.pinned ? "Unpin" : "Pin to the top"}</button>}
          {!p.mine && (p.reported ? <button disabled>Reported to HR</button> : Object.entries(reasons).map(([id, label]) => <button key={id} onClick={() => quick(p.id, { what: "report", reason: id })}>Report: {label}</button>))}
          {p.can_remove && <button onClick={() => quick(p.id, { what: "remove" })}>Take down</button>}</div></details></div>
      {text !== null && <div className="row time-fix"><input autoFocus aria-label="Your comment" value={text} onChange={(e) => setText(e.target.value)} onKeyDown={(e) => e.key === "Enter" && text.trim() && comment()} style={{ flex: 1 }} /><button className="btn small" disabled={!text.trim()} onClick={comment}>Add</button></div>}
      {error && <div className="refusal small">{error}</div>}
    </article>
  );
}

function Thank({ data, send }: { data: any; send: (p: string, b: any) => Promise<string> }) {
  const { toast } = useApp();
  const [form, setForm] = useState({ to: "", value: "helped", text: "" });
  const [key, setKey] = useState(newKey);
  const [error, setError] = useState("");
  const submit = async () => { const problem = await send("/api/together", { ...form, kind: "thanks", idempotency_key: key }); setError(problem); if (!problem) { setForm({ ...form, to: "", text: "" }); setKey(newKey()); toast("Your thanks are on the feed."); } };
  return (
    <section className="panel panel-pad stack time-fix"><div><h2>Thank someone</h2><p className="small muted" style={{ margin: "4px 0 0" }}>{data.thanks_left} left this month. Thanks never count towards ratings or pay.</p></div>
      <label>Who<select value={form.to} onChange={(e) => setForm({ ...form, to: e.target.value })}><option value="">Choose a colleague</option>{data.people.map((p: any) => <option key={p.id} value={p.id}>{p.name}</option>)}</select></label>
      <label>What for<select value={form.value} onChange={(e) => setForm({ ...form, value: e.target.value })}>{Object.entries(data.values).map(([id, l]) => <option key={id} value={id}>{l as string}</option>)}</select></label>
      <label>In your words<textarea rows={2} maxLength={600} value={form.text} onChange={(e) => setForm({ ...form, text: e.target.value })} /></label>
      {error && <div className="refusal small">{error}</div>}<div><button className="btn primary" disabled={!form.to || !form.text.trim() || !data.thanks_left} onClick={submit}>Say thank you</button></div></section>
  );
}
