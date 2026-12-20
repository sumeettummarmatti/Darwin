import { useState } from "react";
import { Paperclip, Plane, Trash2 } from "lucide-react";
import { api } from "../api";
import { readFile } from "../files";
import { useApp } from "../context";
import { usePoll } from "../hooks";

// Expenses and trips. Each line is checked by the server as it is added, so a claim that can be sent has already
// passed the rules. Amounts, limits and who decides all come from the server.
const STATE: Record<string, [string, string]> = {
  waiting: ["Waiting for a decision", "rule"], approved: ["Approved, paid with your next salary", "ok"], paid: ["Paid", "ok"],
  turned_down: ["Turned down", "seal"], stopped: ["Stopped, HR can see why", "seal"],
};
const TRIP_STATE: Record<string, [string, string]> = { ...STATE, approved: ["Approved", "ok"] };
const inr = (v: number) => `₹${Math.round(v).toLocaleString("en-IN")}`;
const nice = (d: string) => new Date(`${d}T00:00:00`).toLocaleDateString("en-IN", { day: "numeric", month: "short" });
const newKey = () => `exp-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
const Tag = ({ s, map = STATE }: { s: string; map?: typeof STATE }) => <span className={`tag ${map[s][1]}`}>{map[s][0]}</span>;

export default function Expenses() {
  const { toast } = useApp();
  const [data, reload, error] = usePoll<any>("/api/expenses", 6000);
  const [tab, setTab] = useState("overview");
  if (error) return <div className="refusal">{error}</div>;
  if (!data) return <div className="empty">Loading your expenses…</div>;
  const tabs: [string, string][] = [["overview", "Overview"], ["mine", "My claims"], ["new", "New claim"], ["trips", "Trips"]];
  if (data.to_decide.length) tabs.push(["decide", `For me to decide (${data.to_decide.length})`]);
  if (data.to_book) tabs.push(["book", `To book (${data.to_book.length})`]);
  if (data.everyone) tabs.push(["all", "Everyone's claims"]);
  const done = (next: string, text: string) => { setTab(next); reload(); toast(text); };
  return (
    <>
      <div className="page-head"><h1>Expenses and trips</h1><p>Get back what you spent for work. Your manager decides, and Finance too for larger claims. Approved claims are paid with your salary.</p></div>
      <div className="tabs" role="tablist">{tabs.map(([id, label]) => <button key={id} role="tab" aria-selected={tab === id} className={tab === id ? "active" : ""} onClick={() => setTab(id)}>{label}</button>)}</div>
      {tab === "overview" && <Overview data={data} go={setTab} onSaved={() => { reload(); toast("Saved."); }} />}
      {tab === "book" && <ToBook data={data} />}
      {tab === "mine" && (data.claims.length ? data.claims.map((c: any) => <Claim key={c.id} c={c} mine />)
        : <div className="empty">No claims yet. <button className="btn small" onClick={() => setTab("new")}>Start one</button></div>)}
      {tab === "new" && <NewClaim data={data} onSent={() => done("mine", "Sent to your manager.")} />}
      {tab === "trips" && <Trips data={data} onSent={() => done("trips", "Sent to your manager.")} />}
      {tab === "decide" && <Decide items={data.to_decide} />}
      {tab === "all" && (data.everyone || []).map((c: any) => <Claim key={c.id} c={c} />)}
    </>
  );
}

function Overview({ data, go, onSaved }: { data: any; go: (tab: string) => void; onSaved: () => void }) {
  const { trips, money } = data.overview, p = data.preferences;
  const save = async (part: string, value: string) => { await api.post("/api/expenses/preferences", { ...p.chosen, [part]: value }); onSaved(); };
  const sum = (value: any, label: string, note = "") => <div key={label}><b className="big-sum">{value}</b><div className="small">{label}</div>{note && <div className="small muted">{note}</div>}</div>;
  const claims = (n: number) => `${n} ${n === 1 ? "claim" : "claims"}`;
  return (
    <div className="split main-first">
      <div className="stack" style={{ gap: 16 }}>
        <section className="panel panel-pad"><div className="row"><h2 style={{ margin: 0 }}>My trips</h2><span className="spacer" /><button className="btn small" onClick={() => go("trips")}>Ask to travel</button></div>
          <div className="sum-row">{sum(trips.ahead, "approved and ahead")}{sum(trips.waiting, "waiting for a decision")}{sum(trips.not_claimed, "finished, nothing claimed yet")}</div></section>
        <section className="panel panel-pad"><div className="row"><h2 style={{ margin: 0 }}>My expenses</h2><span className="spacer" /><button className="btn small" onClick={() => go("new")}>Claim an expense</button></div>
          <div className="sum-row">{sum(inr(money.waiting.amount), "waiting for a decision", claims(money.waiting.claims))}{sum(inr(money.approved.amount), "approved, paid with salary", claims(money.approved.claims))}{sum(inr(money.paid.amount), "paid", claims(money.paid.claims))}</div></section>
      </div>
      <section className="panel panel-pad time-fix"><h2>When I travel, I like</h2>
        {Object.entries(p.choices).map(([part, list]: any) => <label key={part}>{p.names[part]}<select value={p.chosen[part]} onChange={(e) => save(part, e.target.value)}>{Object.entries(list).map(([id, l]) => <option key={id} value={id}>{l as string}</option>)}</select></label>)}
        <p className="small muted">Only you and the travel desk see this. The manager who decides your trip does not.</p></section>
    </div>);
}

function ToBook({ data }: { data: any }) {
  const p = data.preferences;
  if (!data.to_book.length) return <div className="empty">No approved trips are waiting to be booked.</div>;
  return <div className="stack" style={{ gap: 12 }}>{data.to_book.map((t: any) => { const liked = Object.entries(t.preferences).filter(([, v]) => v !== "any").map(([part, v]: any) => p.choices[part][v]); return (
    <section key={t.id} className="panel panel-pad row"><Plane size={18} /><div><b>{t.person}, {t.title}</b><div className="small muted">{route(t)}, {nice(t.start)} to {nice(t.end)}. {data.modes[t.mode]}, {data.classes[t.travel_class].toLowerCase()}.{also(t)}</div><div className="small">{liked.length ? `Likes: ${liked.join(", ").toLowerCase()}` : "No preferences given"}</div></div></section>); })}</div>;
}

function Claim({ c, mine, action }: { c: any; mine?: boolean; action?: any }) {
  const [answer, setAnswer] = useState("");
  const askAi = async () => { const a = await api.post<any>(`/api/expenses/claims/${c.id}/ask-ai-to-approve`); setAnswer(a.refused ? "Refused. Only a person can approve a claim, and the attempt is in the history log." : "Not refused. Open the history log."); };
  return (
    <section className="panel claim">
      <div className="panel-pad row"><div><b>{c.title}</b><div className="small muted">{c.id}{!mine && `, ${c.person}`}{c.trip_id && `, for ${c.trip_id}`}</div></div><span className="spacer" />
        <div className="claim-sum"><b>{inr(c.amount)}</b>{c.advance > 0 && <div className="small muted">{inr(c.advance)} already paid in advance</div>}</div><Tag s={c.state} /></div>
      <Lines lines={c.lines} />
      {(action || (mine && c.state === "waiting")) && <div className="panel-pad row">{action}{mine && <button className="btn small ghost" onClick={askAi}>Ask the AI to approve it</button>}{answer && <span className="refusal small">{answer}</span>}</div>}
    </section>
  );
}

function Lines({ lines }: { lines: any[] }) {
  return (
    <table className="t"><tbody>{lines.map((l, i) => (
      <tr key={i}><td>{nice(l.day)}</td><td><b>{l.label}</b>{l.quantity > 1 && <span className="muted"> for {l.quantity}</span>}{l.merchant && <div className="small muted">{l.merchant}</div>}</td>
        <td>{l.over_by > 0 && <span className="small"><span className="tag rule">{inr(l.over_by)} over the limit</span> {l.reason}</span>}</td>
        <td>{l.receipt_id && <a className="small" href={`/api/expenses/receipts/${l.receipt_id}`}><Paperclip size={13} /> {l.receipt_name}</a>}</td>
        <td className="num">{inr(l.amount_inr)}{l.currency !== "INR" && <div className="small muted">{l.currency} {l.amount}</div>}</td>
        </tr>))}</tbody></table>
  );
}

function NewClaim({ data, onSent }: { data: any; onSent: () => void }) {
  const empty = { category: "meals", day: data.today, amount: "", currency: "INR", tax_amount: "", quantity: 1, merchant: "", reason: "", receipt_id: "", receipt_name: "", with: [] as string[] };
  const [title, setTitle] = useState("");
  const [trip, setTrip] = useState("");
  const [lines, setLines] = useState<any[]>([]);
  const [line, setLine] = useState<any>(empty);
  const [error, setError] = useState("");
  const [receiptBody, setReceiptBody] = useState<any>(null);
  const [receiptNote, setReceiptNote] = useState("");
  const [readingReceipt, setReadingReceipt] = useState(false);
  const [key] = useState(newKey);
  const [busy, setBusy] = useState(false);
  const kind = data.kinds.find((x: any) => x.id === line.category);
  const set = (f: string) => (e: any) => setLine({ ...line, [f]: e.target.value });
  const approved = data.trips.filter((t: any) => t.state === "approved");
  const attempt = async (work: () => Promise<void>) => { setBusy(true); setError(""); try { await work(); } catch (e: any) { setError(e.message); } setBusy(false); };
  const attach = (file?: File) => file && attempt(async () => {
    const uploaded = await readFile(file);
    const kept = await api.post<any>("/api/expenses/receipts", uploaded);
    setReceiptBody(uploaded);
    setLine({ ...line, receipt_id: kept.id, receipt_name: kept.name });
    setReceiptNote(file.type === "application/pdf" ? "Receipt attached. OCR is available for image receipts; enter the details below." : "Receipt attached. Reading text…");
    if (file.type.startsWith("image/")) {
      setReadingReceipt(true);
      try {
        const result = await api.post<any>("/api/expenses/receipts/extract", uploaded);
        setLine((current: any) => ({ ...current, merchant: result.fields.merchant || current.merchant,
          day: result.fields.day || current.day, amount: result.fields.amount ?? current.amount,
          tax_amount: result.fields.tax ?? current.tax_amount,
          currency: result.fields.currency && Object.keys(data.currencies).includes(result.fields.currency) ? result.fields.currency : current.currency }));
        setReceiptNote("OCR filled the fields it could read. Please check and correct them before adding this expense.");
      } catch (e: any) { setReceiptNote(`OCR couldn't read this receipt: ${e.message}. Enter or correct the details below.`); }
      finally { setReadingReceipt(false); }
    }
  });
  const useAi = () => receiptBody && attempt(async () => {
    setReceiptNote("Sending this receipt image to the configured vision provider…");
    const result = await api.post<any>("/api/expenses/receipts/ai-extract", receiptBody);
    setLine((current: any) => ({ ...current, merchant: result.fields.merchant || current.merchant,
      day: result.fields.day || current.day, amount: result.fields.amount ?? current.amount,
      tax_amount: result.fields.tax ?? current.tax_amount,
      currency: result.fields.currency && Object.keys(data.currencies).includes(result.fields.currency) ? result.fields.currency : current.currency }));
    setReceiptNote("AI suggested values. Please check and correct every field before adding the expense.");
  });
  const add = () => attempt(async () => { const ok = await api.post<any>("/api/expenses/lines/check", { ...line, others: lines }); setLines([...lines, { ...ok, label: kind.label }]); setLine({ ...empty, day: line.day }); setReceiptBody(null); setReceiptNote(""); });
  const send = () => attempt(async () => { await api.post("/api/expenses/claims", { title, trip_id: trip || null, lines, idempotency_key: key }); onSent(); });
  return (
    <div className="split main-first">
      <div className="stack" style={{ gap: 16 }}>
        <section className="panel panel-pad time-fix claim-form"><h2>Add an expense</h2>
          <label>Kind<select value={line.category} onChange={set("category")}>{data.kinds.map((x: any) => <option key={x.id} value={x.id}>{x.label}</option>)}</select></label>
          <label>Day<input type="date" max={data.today} value={line.day} onChange={set("day")} /></label>
          {kind.unit && <label>How many {kind.unit}<input type="number" min={1} value={line.quantity} onChange={set("quantity")} /></label>}
          {!kind.rate && <><label>Amount<input inputMode="decimal" value={line.amount} onChange={set("amount")} /></label>
            <label>Currency<select value={line.currency} onChange={set("currency")}>{Object.keys(data.currencies).map((c) => <option key={c}>{c}</option>)}</select></label>
            <label>Paid to<input value={line.merchant} onChange={set("merchant")} /></label>
            {line.receipt_id && <label>Tax shown on receipt<input inputMode="decimal" value={line.tax_amount} onChange={set("tax_amount")} /></label>}
            <label>Receipt<input key={lines.length} type="file" accept="image/png,image/jpeg,application/pdf" onChange={(e) => attach(e.target.files?.[0])} />{line.receipt_name && <span className="small muted">{line.receipt_name} attached</span>}</label>
            {receiptBody?.kind?.startsWith("image/") && <img className="wide" alt="Receipt being checked" src={`data:${receiptBody.kind};base64,${receiptBody.data}`} style={{ maxWidth: "100%", maxHeight: 360, objectFit: "contain", borderRadius: 8 }} />}
            {receiptNote && <div className="small muted wide" aria-live="polite">{receiptNote}</div>}
            {receiptBody?.kind?.startsWith("image/") && <div className="wide row"><button type="button" className="btn small" disabled={busy || readingReceipt} onClick={useAi}>Use AI to read receipt</button><span className="small muted">Optional. The image is sent to the configured vision provider; check all suggested values.</span></div>}
            {readingReceipt && <div className="small muted wide">Reading receipt text…</div>}</>}
          {data.shared.includes(line.category) && <label>Shared with<select value="" onChange={(e) => e.target.value && setLine({ ...line, with: [...line.with, e.target.value] })}><option value="">Add a colleague</option>{data.colleagues.filter((p: any) => !line.with.includes(p.id)).map((p: any) => <option key={p.id} value={p.id}>{p.name}</option>)}</select></label>}
          {data.shared.includes(line.category) && !!line.with.length && <div className="wide row">{line.with.map((id: string) => { const name = data.colleagues.find((p: any) => p.id === id)?.name; return <button key={id} type="button" className="btn small" aria-label={`Remove ${name}`} onClick={() => setLine({ ...line, with: line.with.filter((x: string) => x !== id) })}>{name} ×</button>; })}<span className="small muted">The limit counts {line.with.length + 1} people. They can't claim this meal again.</span></div>}
          <label className="wide">Reason, if it is over the limit<input value={line.reason} onChange={set("reason")} /></label>
          <p className="small muted wide">{kind.rate ? `Paid at ${inr(kind.rate)} a ${kind.unit.replace(/s$/, "")}. No receipt needed.` : `Your limit is ${inr(kind.limit)}${kind.unit ? ` a ${kind.unit.replace(/s$/, "")}` : ""}. Attach a receipt above ${inr(data.receipt_above)}.`} From {data.policy}.</p>
          {error && <div className="refusal small wide">{error}</div>}
          <div className="wide"><button className="btn" disabled={busy || readingReceipt} onClick={add}>Add to claim</button></div>
        </section>
      </div>
      <section className="panel panel-pad stack time-fix"><h2 style={{ margin: 0 }}>Your claim</h2>
        <label>What was it for?<input value={title} placeholder="Client visit in Pune" onChange={(e) => setTitle(e.target.value)} /></label>
        {!!approved.length && <label>Trip (optional)<select value={trip} onChange={(e) => setTrip(e.target.value)}><option value="">Not for a trip</option>{approved.map((t: any) => <option key={t.id} value={t.id}>{t.title}, {nice(t.start)}</option>)}</select></label>}
        {lines.length ? lines.map((l, i) => (
          <div key={i} className="row small"><div><b>{l.label}</b>, {nice(l.day)}{l.receipt_name && <div className="muted">{l.receipt_name}</div>}{l.tax_amount != null && <div className="muted">Receipt tax: {inr(Number(l.tax_amount))}</div>}{!!l.with_names?.length && <div className="muted">Shared with {l.with_names.join(", ")}</div>}{l.over_by > 0 && <div className="muted">{inr(l.over_by)} over the limit</div>}</div><span className="spacer" />{inr(l.amount_inr)}
            <button className="btn small ghost" aria-label={`Remove ${l.label}`} onClick={() => setLines(lines.filter((_, n) => n !== i))}><Trash2 size={14} /></button></div>)) : <p className="small muted" style={{ margin: 0 }}>Expenses you add appear here.</p>}
        <div className="row"><b>{inr(lines.reduce((s, l) => s + l.amount_inr, 0))}</b><span className="spacer" /><button className="btn primary" disabled={busy || !lines.length || !title.trim()} onClick={send}>Send the claim</button></div>
      </section>
    </div>
  );
}

const route = (t: any) => [t.origin, ...(t.stops || []), t.destination].join(" to ") + (t.trip_kind === "return" ? " and back" : "");
const also = (t: any) => `${t.hotel_nights ? ` Hotel for ${t.hotel_nights} ${t.hotel_nights === 1 ? "night" : "nights"}.` : ""}${t.with?.length ? ` With ${t.with.join(", ")}.` : ""}`;

function Trips({ data, onSent }: { data: any; onSent: () => void }) {
  const [form, setForm] = useState<any>({ title: "", origin: "", destination: "", start: data.today, end: data.today, mode: "flight", travel_class: "economy", estimate: "", advance: "", reason: "", trip_kind: "return", stops: [""], hotel_nights: "", with: [] });
  const [error, setError] = useState("");
  const [key, setKey] = useState(newKey);
  const set = (f: string) => (e: any) => setForm({ ...form, [f]: e.target.value });
  async function send() { try { await api.post("/api/expenses/trips", { ...form, idempotency_key: key }); setError(""); setKey(newKey()); onSent(); } catch (e: any) { setError(e.message); } }
  const field = (f: string, label: string, type = "text") => <label>{label}<input type={type} value={form[f]} onChange={set(f)} /></label>;
  return (
    <div className="split main-first">
      <section className="stack" style={{ gap: 12 }}>
        {!data.trips.length && <div className="empty">No trips yet. Ask for one before you travel.</div>}
        {data.trips.map((t: any) => <div key={t.id} className="panel panel-pad row"><Plane size={18} /><div><b>{t.title}</b><div className="small muted">{route(t)}, {nice(t.start)} to {nice(t.end)}. About {inr(t.estimate)}{t.advance > 0 && `, ${inr(t.advance)} in advance`}.{also(t)}</div></div><span className="spacer" /><Tag s={t.state} map={TRIP_STATE} /></div>)}
      </section>
      <section className="panel panel-pad time-fix claim-form"><h2>Ask to travel</h2>
        <label className="wide">What is it for?<input value={form.title} onChange={set("title")} /></label>
        <div className="wide row" role="radiogroup" aria-label="Kind of trip">{Object.entries(data.trip_kinds).map(([id, l]) => <label key={id} className="pay-choice"><input type="radio" name="trip_kind" checked={form.trip_kind === id} onChange={() => setForm({ ...form, trip_kind: id })} />{l as string}</label>)}</div>
        {field("origin", "From")}{field("destination", form.trip_kind === "several" ? "Last city" : "To")}
        {form.trip_kind === "several" && <div className="wide stack" style={{ gap: 8 }}>{form.stops.map((s: string, n: number) => <label key={n}>Stop {n + 1}<input value={s} onChange={(e) => setForm({ ...form, stops: form.stops.map((x: string, i: number) => (i === n ? e.target.value : x)) })} /></label>)}
          {form.stops.length < 4 && <div><button className="btn small" onClick={() => setForm({ ...form, stops: [...form.stops, ""] })}>Add a stop</button></div>}</div>}
        {field("start", "First day", "date")}{field("end", "Last day", "date")}
        <label>How<select value={form.mode} onChange={set("mode")}>{Object.entries(data.modes).map(([id, l]) => <option key={id} value={id}>{l as string}</option>)}</select></label>
        <label>Class<select value={form.travel_class} onChange={set("travel_class")}>{Object.entries(data.classes).map(([id, l]) => <option key={id} value={id}>{l as string}</option>)}</select></label>
        {field("hotel_nights", "Hotel nights, if any", "number")}
        <label>Travelling with<select value="" onChange={(e) => e.target.value && setForm({ ...form, with: [...form.with, e.target.value] })}><option value="">Add a colleague</option>{data.colleagues.filter((p: any) => !form.with.includes(p.id)).map((p: any) => <option key={p.id} value={p.id}>{p.name}</option>)}</select></label>
        {!!form.with.length && <div className="wide row">{form.with.map((id: string) => { const name = data.colleagues.find((p: any) => p.id === id)?.name; return <button key={id} className="btn small" aria-label={`Remove ${name}`} onClick={() => setForm({ ...form, with: form.with.filter((x: string) => x !== id) })}>{name} ×</button>; })}<span className="small muted">Each person still asks for their own trip.</span></div>}
        {field("estimate", "Estimated cost, ₹")}{field("advance", `Advance, ₹ (up to ${data.advance_share * 100}%)`)}
        <label className="wide">Anything your manager should know<input value={form.reason} onChange={set("reason")} /></label>
        {error && <div className="refusal small wide">{error}</div>}
        <div className="wide row"><button className="btn primary" onClick={send}>Send the request</button><span className="small muted">This asks for approval. It does not book tickets or hotels.</span></div>
      </section>
    </div>
  );
}

function Decide({ items }: { items: any[] }) {
  const { go } = useApp();
  const open = <button className="btn primary small" onClick={() => go("inbox")}>Decide in Approvals</button>;
  return <>{items.map((i) => i.kind === "claim" ? <Claim key={i.id} c={i} action={open} /> : (
    <section key={i.id} className="panel panel-pad row claim"><Plane size={18} /><div><b>{i.person}: {i.title}</b><div className="small muted">{route(i)}, {nice(i.start)} to {nice(i.end)}. About {inr(i.estimate)}, {inr(i.advance)} in advance.{also(i)} {i.reason}</div></div><span className="spacer" />{open}</section>))}</>;
}
