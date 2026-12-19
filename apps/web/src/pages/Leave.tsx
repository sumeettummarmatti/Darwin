import { t as say } from "../languages";
import { useEffect, useState } from "react";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { api } from "../api";
import { useApp } from "../context";
import { usePoll } from "../hooks";

// Leave: balances, a calendar to pick days on, what would happen before you send, your requests, and (for managers)
// the team's next three weeks. Days, balances and who decides all come from the server.
const STATE: Record<string, [string, string]> = {
  booked: ["Booked", "ok"], waiting: ["Waiting for your manager", "rule"], waiting_hr: ["Waiting for the HR Head", "rule"],
  turned_down: ["Turned down", "seal"], cancelled: ["Cancelled", ""], stopped: ["Stopped, HR can see why", "seal"],
};
const ROUTE: Record<string, string> = { auto: "This is within your limits, so it is booked as soon as you send it.", manager: "Your manager decides this one", exception: "The HR Head decides this one" };
const n = (v: number) => `${+v.toFixed(1)}`;
const daysWord = (v: number) => `${n(v)} ${v === 1 ? "day" : "days"}`;
const nice = (d: string, o: any = { weekday: "short", day: "numeric", month: "short" }) => new Date(`${d}T00:00:00`).toLocaleDateString("en-IN", o);
const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;

export default function Leave() {
  const { toast } = useApp();
  const [data, reload, error] = usePoll<any>("/api/leave", 6000);
  const [range, setRange] = useState<[string, string] | null>(null);
  if (error) return <div className="refusal">{error}</div>;
  if (!data) return <div className="empty">Loading your leave…</div>;

  // First click picks a day; a later day after it stretches the range; anything else starts again.
  const pick = (d: string) => setRange(range && range[0] === range[1] && d > range[0] ? [range[0], d] : [d, d]);
  const act = async (path: string, body: any, done: string) => {
    try { await api.post(path, body); toast(done); } catch (e: any) { toast(e.message); }
    reload();
  };

  return (
    <>
      <div className="page-head"><h1>{say("Leave")}</h1><p>Pick your days on the calendar. Short requests with notice are booked straight away; longer ones go to your manager.</p></div>
      <section className="leave-balances">{data.types.map((t: any) => <Balance key={t.id} t={t} state={data.state} yearEnd={data.year_end} />)}</section>
      <div className="split main-first">
        <div className="stack" style={{ gap: 16 }}>
          <section className="panel panel-pad"><Calendar data={data} range={range} pick={pick} /></section>
          {!!data.team.people.length && <Team team={data.team} />}
        </div>
        <div className="stack" style={{ gap: 16 }}>
          <Request key={range?.join()} data={data} range={range} onClear={() => setRange(null)}
            onSent={(state) => { setRange(null); reload(); toast(state === "booked" ? "Booked." : "Sent. You will see the answer here."); }} />
          <section className="panel panel-pad stack"><h2 style={{ margin: 0 }}>{say("My requests")}</h2>
            {!data.bookings.length && <p className="small muted" style={{ margin: 0 }}>Nothing yet. Leave you book here or in chat shows up in this list.</p>}
            {data.bookings.slice(0, 8).map((b: any) => (
              <div key={b.run_id} className="leave-row small">
                <div><b>{b.dates.length > 1 ? `${nice(b.dates[0])} to ${nice(b.dates[b.dates.length - 1])}` : nice(b.dates[0])}</b>
                  <div className="muted">{daysWord(b.days)} {data.types.find((t: any) => t.id === b.leave_type)?.label.toLowerCase() || b.leave_type}{b.part !== "full" && `, ${data.parts[b.part].toLowerCase()}`}</div></div>
                <span className="spacer" /><span className={`tag ${STATE[b.state][1]}`}>{STATE[b.state][0]}</span>
                {b.can_cancel && <button className="btn small ghost" onClick={() => act(`/api/leave/requests/${b.run_id}/cancel`, {}, "Cancelled. The days are back in your balance.")}>Cancel</button>}
              </div>))}
          </section>
          <section className="panel panel-pad stack"><h2 style={{ margin: 0 }}>{say("Holidays ahead")}</h2>
            {data.holidays.map((h: any) => (
              <div key={h.day} className="row small"><span>{h.name}</span><span className="spacer" /><span className="muted">{nice(h.day)}</span>
                {h.kind === "optional" && (h.mine ? <span className="tag ok">Chosen</span> : <button className="btn small" onClick={() => act("/api/leave/holidays", { day: h.day }, `${h.name} is now a day off for you.`)}>Take it</button>)}</div>))}
          </section>
        </div>
      </div>
    </>
  );
}

function Balance({ t, state, yearEnd }: { t: any; state: string; yearEnd: any }) {
  const total = Math.max(t.available + t.booked, 1);
  const end = new Date(2000, yearEnd.month - 1, yearEnd.day).toLocaleDateString("en-IN", { day: "numeric", month: "long" });
  return (
    <div className="leave-balance">
      <div className="leave-n">{n(t.available)}</div>
      <div className="leave-what"><b>{say(t.label)}</b>
        <div className="leave-bar" title={`${n(t.available)} left, ${n(t.waiting)} waiting, ${n(t.booked)} booked`}>
          <i style={{ width: `${(100 * Math.max(t.available - t.waiting, 0)) / total}%` }} /><i className="waiting" style={{ width: `${(100 * Math.min(t.waiting, t.available)) / total}%` }} /></div>
        <p className="small muted">{t.yearly != null && `${t.yearly} a year in ${state || "your office"}. `}{t.booked > 0 && `${n(t.booked)} booked. `}{t.waiting > 0 && `${n(t.waiting)} waiting. `}
          {t.lapses > 0 ? `${n(t.lapses)} will lapse after ${end}.` : `All of it carries past ${end}.`}</p>
        <details className="small leave-terms"><summary>Rules for this leave</summary><dl>{t.terms.map((x: any) => <div key={x.ask}><dt>{x.ask}</dt><dd>{x.answer}</dd></div>)}</dl><span className="muted">From {t.rule_ids.join(", ")} in {t.packs.join(" and ")}.</span></details></div>
    </div>
  );
}

function Calendar({ data, range, pick }: { data: any; range: [string, string] | null; pick: (d: string) => void }) {
  const [shift, setShift] = useState(0);
  const now = new Date(`${data.today}T00:00:00`);
  const first = new Date(now.getFullYear(), now.getMonth() + shift, 1);
  const cells = Array.from({ length: 42 }, (_, i) => new Date(first.getFullYear(), first.getMonth(), 1 - ((first.getDay() + 6) % 7) + i));
  const mark: Record<string, string> = {};
  data.bookings.forEach((b: any) => ["booked", "waiting", "waiting_hr"].includes(b.state) && b.dates.forEach((d: string) => { mark[d] = b.state === "booked" ? "booked" : "asked"; }));
  const holiday: Record<string, string> = Object.fromEntries(data.holidays.map((h: any) => [h.day, h.name]));
  return (
    <>
      <div className="row"><h2 style={{ margin: 0 }}>{first.toLocaleDateString("en-IN", { month: "long", year: "numeric" })}</h2><span className="spacer" />
        <button className="btn small" aria-label="Earlier month" onClick={() => setShift(shift - 1)}><ChevronLeft size={16} /></button>
        <button className="btn small" aria-label="Later month" onClick={() => setShift(shift + 1)}><ChevronRight size={16} /></button></div>
      <div className="leave-cal">
        {["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map((d) => <span key={d} className="leave-dow">{d}</span>)}
        {cells.map((c) => {
          const d = iso(c), off = data.weekly_off.includes((c.getDay() + 6) % 7) || data.days_off.includes(d);
          const cls = [c.getMonth() !== first.getMonth() && "out", off && "off", mark[d], d === data.today && "today", range && d >= range[0] && d <= range[1] && "in"].filter(Boolean).join(" ");
          return <button key={d} className={cls} onClick={() => pick(d)} aria-label={`${nice(d)}${holiday[d] ? `, ${holiday[d]}` : ""}${mark[d] ? `, ${mark[d]}` : ""}`}><b>{c.getDate()}</b>{holiday[d] && <small>{holiday[d]}</small>}</button>;
        })}
      </div>
      <div className="row small muted leave-legend"><span><i className="off" />Day off</span><span><i className="booked" />Booked</span><span><i className="asked" />Waiting</span></div>
    </>
  );
}

function Request({ data, range, onSent, onClear }: { data: any; range: [string, string] | null; onSent: (state: string) => void; onClear: () => void }) {
  const [form, setForm] = useState({ leave_type: "casual", part: "full", note: "" });
  const [plan, setPlan] = useState<any>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const single = range && range[0] === range[1];
  const body = range && { start: range[0], end: range[1], ...form, part: single ? form.part : "full" };

  useEffect(() => {
    if (!body) return;
    let current = true;
    api.post<any>("/api/leave/check", body).then((p) => { if (current) { setPlan(p); setError(""); } }).catch((e: any) => { if (current) { setPlan(null); setError(e.message); } });
    return () => { current = false; };
  }, [range?.[0], range?.[1], form.leave_type, form.part]);

  if (!range) return <section className="panel panel-pad"><h2 style={{ margin: 0 }}>{say("Ask for leave")}</h2><p className="small muted" style={{ margin: "4px 0 0" }}>Choose a day on the calendar. Choose a later one to make it longer.</p></section>;
  async function send() {
    setBusy(true);
    try { onSent((await api.post<any>("/api/leave/requests", body!)).state); } catch (e: any) { setError(e.message); setBusy(false); }
  }
  return (
    <section className="panel panel-pad stack time-fix">
      <h2 style={{ margin: 0 }}>{single ? nice(range[0]) : `${nice(range[0])} to ${nice(range[1])}`}</h2>
      <label>Type<select value={form.leave_type} onChange={(e) => setForm({ ...form, leave_type: e.target.value })}>{data.types.map((t: any) => <option key={t.id} value={t.id}>{t.label} ({n(t.available)} left)</option>)}</select></label>
      {single && <label>How much of the day<select value={form.part} onChange={(e) => setForm({ ...form, part: e.target.value })}>{Object.entries(data.parts).map(([id, l]) => <option key={id} value={id}>{id === "full" ? "The whole day" : l as string}</option>)}</select></label>}
      <label>Note for whoever decides (optional)<textarea rows={2} value={form.note} onChange={(e) => setForm({ ...form, note: e.target.value })} /></label>
      {plan && <div className="small stack" style={{ gap: 4 }}>
        <div><b>{daysWord(plan.days)} of leave</b>{plan.skipped > 0 && `, not counting ${plan.skipped} ${plan.skipped === 1 ? "day" : "days"} off`}. {plan.balance_after >= 0 ? `${n(plan.balance_after)} left afterwards.` : `That is ${n(-plan.balance_after)} more than you have.`}</div>
        <div>{ROUTE[plan.route]}{plan.route !== "auto" && `: ${plan.reason}.`}</div>
        {plan.certificate_required && <div>Please give HR a medical certificate when you are back.</div>}
        {plan.teammates_away > 0 && <div className="muted">{plan.teammates_away} of your team {plan.teammates_away === 1 ? "is" : "are"} already away then.</div>}
        <div className="muted">Decided by {plan.rule_ids.join(", ")} in {plan.policy}.</div></div>}
      {error && <div className="refusal small">{error}</div>}
      <div className="row"><button className="btn primary" disabled={!plan || busy} onClick={send}>{plan && plan.route !== "auto" ? "Send the request" : "Book it"}</button><button className="btn ghost" onClick={onClear}>Clear</button></div>
    </section>
  );
}

function Team({ team }: { team: any }) {
  const WORD: Record<string, string> = { in: "working", off: "day off", away: "away", asked: "asked for leave" };
  const peak = Math.max(...team.days.map((_: string, i: number) => team.people.filter((p: any) => p.days[i] === "away").length));
  return (
    <section className="panel panel-pad"><h2 style={{ margin: 0 }}>My team, next three weeks</h2>
      <p className="small muted" style={{ margin: "4px 0 10px" }}>{peak ? `At most ${peak} away on the same day.` : "Nobody has booked leave in this time."} You see dates only, never the reason.</p>
      <div className="leave-team" style={{ gridTemplateColumns: `minmax(110px, 1.6fr) repeat(${team.days.length}, 1fr)` }}>
        <span />{team.days.map((d: string) => <span key={d} className="leave-dow">{+d.slice(8)}</span>)}
        {team.people.map((p: any) => [<span key={p.person_id} className="small">{p.name}{p.second && <span className="muted"> (you guide)</span>}</span>, ...p.days.map((s: string, i: number) => <i key={p.person_id + i} className={s} title={`${p.name}: ${WORD[s]} on ${nice(team.days[i])}`} />)])}
      </div></section>
  );
}
