import { t as say } from "../languages";
import { Pin, PinOff } from "lucide-react";
import { useState } from "react";
import { api } from "../api";
import { useApp } from "../context";
import { usePoll } from "../hooks";

// Stories: the same numbers as Reports, read out one question at a time. Pinned answers have their own tab.
export default function Stories() {
  const { go } = useApp();
  const [data, reload, error] = usePoll<any>("/api/stories", 20000);
  const [tab, setTab] = useState("");
  if (error) return <div className="refusal">{error}</div>;
  if (!data) return <div className="empty">Reading the numbers…</div>;
  const pinned = data.stories.flatMap((s: any) => s.cards).filter((c: any) => data.pins.includes(c.id));
  const tabs = [...data.stories, ...(pinned.length ? [{ id: "pinned", title: `Pinned (${pinned.length})`, cards: pinned }] : [])];
  const story = tabs.find((t) => t.id === tab) || tabs[0];
  const pin = async (id: string, on: boolean) => { await api.post(`/api/stories/${id}/pin`, { on }); reload(); };
  return (
    <>
      <div className="page-head"><h1>{say("Stories")}</h1><p>What the reports say, in plain sentences. The figures are the ones you would see in Reports.</p></div>
      {!story ? <div className="empty">There is not enough data for a story yet.</div> : <>
        <div className="row org-bar"><div className="seg" role="group" aria-label="Story">{tabs.map((t) => <button key={t.id} aria-pressed={t === story} className={`btn ${t === story ? "primary" : ""}`} onClick={() => setTab(t.id)}>{t.title}</button>)}</div>
          <span className="spacer" /><button className="btn small ghost" onClick={() => go("reports")}>Open Reports</button></div>
        <div className="story-cards">{story.cards.map((c: any) => { const on = data.pins.includes(c.id); return (
          <section key={c.id} className="panel panel-pad"><div className="row"><h2>{c.question}</h2><span className="spacer" /><button className="btn small ghost" aria-label={`${on ? "Unpin" : "Pin"}: ${c.question}`} onClick={() => pin(c.id, !on)}>{on ? <PinOff size={15} /> : <Pin size={15} />} {on ? "Unpin" : "Pin"}</button></div>
            <p className="story-answer">{c.answer}</p><Bars bars={c.bars} unit={c.unit} /><p className="small muted">{c.note}</p></section>); })}</div></>}
    </>
  );
}

export function Bars({ bars, unit }: { bars: { label: string; value: number }[]; unit: string }) {
  const most = Math.max(...bars.map((b) => Math.abs(b.value)), 1);
  return <div className="story-bars">{bars.map((b) => <div key={b.label}><span>{b.label}</span><i><b className={b.value < 0 ? "less" : ""} style={{ width: `${(100 * Math.abs(b.value)) / most}%` }} /></i><span className="num">{b.value}{unit}</span></div>)}</div>;
}
