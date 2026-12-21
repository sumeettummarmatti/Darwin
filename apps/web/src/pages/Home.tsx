import { AppPicture } from "../components/AppPicture";
import { t } from "../languages";
import { useState } from "react";
import { ChevronRight, Footprints, Inbox } from "lucide-react";
import { useApp } from "../context";
import { usePoll } from "../hooks";
import { humanize } from "../components/Pretty";

// The first screen after signing in: what is waiting for you, the things people ask for most, and what is new.
type Page = { id: string; label: string; icon: any; group: string };
const ASK: [string, string][] = [["leave", "Take leave"], ["attendance", "Check in or out"], ["expenses", "Claim an expense"], ["tickets", "Get help"], ["letters", "Make a letter"], ["together", "Thank someone"]];
const nice = (d: string) => new Date(`${d}T00:00:00`).toLocaleDateString("en-IN", { day: "numeric", month: "short" });

export default function Home({ pages }: { pages: Page[] }) {
  const { user, go } = useApp();
  const [queue] = usePoll<any[]>("/api/queue?status=open", 3000);
  const [feed] = usePoll<any>("/api/together", 15000);
  const [journeys] = usePoll<any>("/api/journeys", 15000);
  const mine = (queue || []).filter((q) => q.can_decide);
  const steps = (journeys?.mine || []).flatMap((j: any) => j.tasks.filter((x: any) => x.yours && !x.done_at && j.state !== "stopped").map((x: any) => ({ ...x, label: j.label })));
  const asks = ASK.map(([id, label]) => ({ label, page: pages.find((p) => p.id === id) })).filter((a) => a.page);
  const shortcuts = pages.filter((p) => !["home", "apps", "story", "inbox", "pay", "performance", "chat"].includes(p.id) && !ASK.some(([id]) => id === p.id)).slice(0, 8);
  return (
    <div className="home">
      <div className="home-main">
        <Slides slides={[
          <><h1>{t("Hello, {name}", { name: user.name.split(" ")[0] })}</h1><p>{mine.length ? t("Decisions waiting for you: {n}", { n: mine.length }) : t("Nothing is waiting for you.")}</p></>,
          ...(feed?.news || []).slice(0, 3).map((n: any) => <><h1>{n.text}</h1><p>{n.name}</p></>),
        ]} />
        <section className="panel panel-pad"><div className="row"><h2>{t("Waiting for you")}{mine.length + steps.length > 0 && ` (${mine.length + steps.length})`}</h2><span className="spacer" />{mine.length > 0 && <button className="btn small ghost" onClick={() => go("inbox")}>{t("See all {n}", { n: mine.length })}</button>}</div>
          {mine.slice(0, 4).map((q) => <button key={q.id} className="task-row" onClick={() => go("inbox")}><i aria-hidden><Inbox size={17} /></i><span><span>{q.question || q.title}</span>
            <span className="small muted">{humanize(q.area)}, since {nice(q.created_at.slice(0, 10))}</span></span><ChevronRight size={18} aria-hidden /></button>)}
          {steps.slice(0, 3).map((x: any) => <button key={x.journey_id + x.task_id} className="task-row" onClick={() => go("journeys")}><i aria-hidden><Footprints size={17} /></i><span><span>{x.title} <span className={`tag ${x.late ? "seal" : ""}`}>By {nice(x.due)}</span></span>
            <span className="small muted">{x.label}</span></span><ChevronRight size={18} aria-hidden /></button>)}
          {!mine.length && !steps.length && <p className="muted" style={{ margin: "8px 0 0" }}>{t("You are up to date.")}</p>}</section>
        <section className="panel panel-pad"><div className="row"><h2>{t("Your apps")}</h2><span className="spacer" /><button className="btn small ghost" onClick={() => go("apps")}>{t("All apps")}</button></div>
          <div className="app-grid">{shortcuts.map((p) => <button key={p.id} className={`app-tile tint-${p.group.toLowerCase()}`} onClick={() => go(p.id)}><i><AppPicture page={p} /></i><span>{p.label}</span></button>)}</div></section>
      </div>
      <aside className="home-side">
        <section className="panel panel-pad"><h2>{t("Quick requests")}</h2><div className="ask-grid">{asks.map(({ label, page }, i) => { return <button key={label} className={`ask ask-${i % 3}`} onClick={() => go(page!.id)}><AppPicture page={page!} size={24} /><span>{t(label)}</span></button>; })}</div></section>
        {feed?.moments?.length > 0 && <section className="panel panel-pad"><h2>{t("Work anniversaries")}</h2>{feed.moments.slice(0, 4).map((m: any) => <p key={m.name} className="small" style={{ margin: "8px 0 0" }}><b>{m.name}</b>, {m.years} {m.years === 1 ? "year" : "years"} on {nice(m.day)}</p>)}</section>}
      </aside>
    </div>
  );
}

// The greeting and the company news share one card. It moves only when somebody presses a dot.
function Slides({ slides }: { slides: any[] }) {
  const [at, setAt] = useState(0);
  return <section className="panel home-hello"><div className="slide" aria-live="polite">{slides[Math.min(at, slides.length - 1)]}</div>
    {slides.length > 1 && <div className="dots">{slides.map((_, i) => <button key={i} aria-label={`Show ${i + 1} of ${slides.length}`} aria-current={i === at} onClick={() => setAt(i)} />)}</div>}</section>;
}
