import { FormEvent, ReactNode, useEffect, useState } from "react";
import { Info } from "lucide-react";
import { api } from "../api";
import { useApp } from "../context";
import { readFile } from "../files";

// The cards the assistant opens inside a conversation. A card only collects details: it calls the same services
// as the pages, so the same rules refuse the same things, and a manager still decides what a manager must decide.

export type Card = { kind: string; values?: any };
type Props = { values: any; data: any; done: (said: string) => void };

const nice = (d: string) => new Date(`${d}T00:00:00`).toLocaleDateString("en-IN", { weekday: "short", day: "numeric", month: "short", year: "numeric" });
const newKey = () => crypto.randomUUID();

function Facts({ rows }: { rows: [string, ReactNode][] }) {
  return <dl className="card-facts">{rows.filter(([, v]) => v).map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>;
}

/** Runs a send once at a time, and keeps what the server refused on the card. */
function useSend() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const run = async (work: () => Promise<void>) => {
    setBusy(true); setError("");
    try { await work(); } catch (e: any) { setError(e.message); } finally { setBusy(false); }
  };
  return { busy, run, error, refusal: error && <div className="refusal small" role="alert">{error}</div> };
}

const ROUTE: Record<string, string> = { auto: "Booked straight away", manager: "Your manager decides", exception: "The HR Head decides, as an exception" };

function LeaveCard({ values, data, done }: Props) {
  const tomorrow = values.start || data.today;
  const [form, setForm] = useState({ leave_type: values.leave_type || data.types[0].id, start: tomorrow, end: values.end || tomorrow, part: "full", note: "" });
  const [editing, setEditing] = useState(!values.start);
  const [plan, setPlan] = useState<any>(null);
  const [problem, setProblem] = useState("");
  const { busy, run, refusal } = useSend();
  const single = form.start === form.end;
  const body = { ...form, part: single ? form.part : "full" };
  const type = data.types.find((t: any) => t.id === form.leave_type);
  useEffect(() => {
    let current = true;
    api.post("/api/leave/check", body).then((p) => { if (current) { setPlan(p); setProblem(""); } }).catch((e: any) => { if (current) { setPlan(null); setProblem(e.message); } });
    return () => { current = false; };
  }, [form.leave_type, form.start, form.end, body.part]);
  const send = () => run(async () => {
    const { state } = await api.post("/api/leave/requests", body);
    done(state === "booked" ? `Done. Your ${type.label.toLowerCase()} is booked.` : `Sent. ${ROUTE[plan.route]}, and you'll hear back here.`);
  });
  return (
    <>
      <h3>Leave request</h3>
      {editing ? <>
        <label>Leave type<select value={form.leave_type} onChange={(e) => setForm({ ...form, leave_type: e.target.value })}>{data.types.map((t: any) => <option key={t.id} value={t.id}>{t.label} ({t.available} left)</option>)}</select></label>
        <div className="card-pair">
          <label>From<input type="date" value={form.start} onChange={(e) => setForm({ ...form, start: e.target.value, end: e.target.value > form.end ? e.target.value : form.end })} /></label>
          <label>To<input type="date" value={form.end} min={form.start} onChange={(e) => setForm({ ...form, end: e.target.value })} /></label>
        </div>
        {single && <label>How much of the day<select value={form.part} onChange={(e) => setForm({ ...form, part: e.target.value })}>{Object.entries(data.parts).map(([id, l]) => <option key={id} value={id}>{id === "full" ? "The whole day" : l as string}</option>)}</select></label>}
      </> : <><p>Please check the details below.</p><Facts rows={[["Leave type", type.label], ["From", nice(form.start)], ["To", nice(form.end)]]} /></>}
      {plan && <Facts rows={[["Working days", plan.days], ["Left afterwards", String(plan.balance_after)], ["Who decides", ROUTE[plan.route]]]} />}
      <input value={form.note} maxLength={300} onChange={(e) => setForm({ ...form, note: e.target.value })} placeholder="Add a message for whoever decides" aria-label="Message for whoever decides" />
      {problem && <div className="refusal small" role="alert">{problem}</div>}{refusal}
      <div className="card-actions"><button disabled={!plan || busy} onClick={send}>Apply</button>{!editing && <button onClick={() => setEditing(true)}>Edit</button>}</div>
    </>
  );
}

function CheckInCard({ data, done }: Props) {
  const { busy, run, refusal } = useSend();
  const { today } = data;
  const clock = (direction: "in" | "out", place = "") => run(async () => {
    const after = (await api.post("/api/attendance/clock", { direction, place })).today;
    done(direction === "in" ? `Checked in at ${after.time_in}.` : `Checked out at ${after.time_out}.`);
  });
  if (today.time_out) return <><h3>Attendance</h3><p>You checked in at {today.time_in} and out at {today.time_out} today.</p></>;
  return (
    <><h3>{today.time_in ? "Check out" : "Check in"}</h3>
      <p>{today.time_in ? `You checked in at ${today.time_in}.` : "Where are you working from today?"}</p>{refusal}
      <div className="card-actions">{today.time_in ? <button disabled={busy} onClick={() => clock("out")}>Check out</button>
        : Object.entries(data.places).map(([id, l]) => <button key={id} disabled={busy} onClick={() => clock("in", id)}>{l as string}</button>)}</div></>
  );
}

function AttendanceCard({ data, done }: Props) {
  const toFix = data.days.find((d: any) => ["incomplete", "absent", "short"].includes(d.status) && !data.requests.some((r: any) => r.day === d.day && r.state === "waiting"));
  const [form, setForm] = useState({ day: toFix?.day || data.today.day, time_in: toFix?.time_in || "09:30", time_out: toFix?.time_out || "18:30", place: "office", reason: "forgot", note: "" });
  const [key] = useState(newKey);
  const [checking, setChecking] = useState(false);
  const { busy, run, refusal } = useSend();
  const set = (field: string) => (e: any) => setForm({ ...form, [field]: e.target.value });
  const send = () => run(async () => {
    await api.post("/api/attendance/requests", { ...form, idempotency_key: key });
    done(`Sent to your manager: ${nice(form.day)}, ${form.time_in} to ${form.time_out}.`);
  });
  if (checking) return (
    <><h3>Attendance correction</h3><p>Please check the details below.</p>
      <Facts rows={[["Day", nice(form.day)], ["In", form.time_in], ["Out", form.time_out], ["Place", data.places[form.place]], ["Reason", data.reasons[form.reason]], ["Message", form.note]]} />{refusal}
      <div className="card-actions"><button disabled={busy} onClick={send}>Send to my manager</button><button onClick={() => setChecking(false)}>Edit</button></div></>
  );
  return (
    <><h3>Attendance correction</h3>{toFix && <p>{nice(toFix.day)} is missing something, so I've started with that day.</p>}
      <label>Day<input type="date" value={form.day} max={data.today.day} onChange={set("day")} /></label>
      <div className="card-pair"><label>In<input type="time" value={form.time_in} onChange={set("time_in")} /></label><label>Out<input type="time" value={form.time_out} onChange={set("time_out")} /></label></div>
      <label>Place<select value={form.place} onChange={set("place")}>{Object.entries(data.places).map(([id, l]) => <option key={id} value={id}>{l as string}</option>)}</select></label>
      <label>Reason<select value={form.reason} onChange={set("reason")}>{Object.entries(data.reasons).map(([id, l]) => <option key={id} value={id}>{l as string}</option>)}</select></label>
      <input value={form.note} onChange={set("note")} placeholder="Add a message for your manager" aria-label="Message for your manager" />
      <div className="card-actions"><button onClick={() => setChecking(true)}>Next</button></div></>
  );
}

/** Find somebody by name: among `among` when the card may only offer certain people, else the whole directory. */
function FindPerson({ label, choose, among }: { label: string; choose: (p: any) => void; among?: { id: string; name: string }[] }) {
  const [name, setName] = useState("");
  const [found, setFound] = useState<any[] | null>(null);
  const search = async (e: FormEvent) => {
    e.preventDefault();
    const wanted = name.trim();
    if (!wanted) return;
    const people = among ? among.filter((p) => p.name.toLowerCase().includes(wanted.toLowerCase())).map((p) => ({ id: p.id, display_name: p.name }))
      : (await api.get(`/api/org/people?q=${encodeURIComponent(wanted)}`)).people;
    setFound(people.slice(0, 6));
  };
  return (
    <form onSubmit={search} className="card-find">
      <label>{label}<input value={name} onChange={(e) => setName(e.target.value)} placeholder="Type a name" /></label>
      <div className="card-actions"><button>Find</button></div>
      {found && (found.length ? <div className="card-choices">{found.map((p) => <button type="button" key={p.id} onClick={() => choose(p)}><b>{p.display_name}</b>{p.title && <span>{p.title}, {p.city}</span>}</button>)}</div> : <p className="muted">Nobody here has that name.</p>)}
    </form>
  );
}

function ThanksCard({ data, done }: Props) {
  const [value, setValue] = useState("");
  const [to, setTo] = useState<any>(null);
  const [text, setText] = useState("");
  const [key] = useState(newKey);
  const { busy, run, refusal } = useSend();
  const send = () => run(async () => {
    await api.post("/api/together", { kind: "thanks", to: to.id, value, text, idempotency_key: key });
    done(`Your thanks to ${to.display_name} are on the company feed.`);
  });
  return (
    <><h3>Thank a colleague</h3><p>{data.thanks_left} left this month. Thanks never count towards ratings or pay.</p>
      <div className="card-label">What for?</div>
      <div className="card-actions">{Object.entries(data.values).map(([id, l]) => <button key={id} aria-pressed={value === id} onClick={() => setValue(id)}>{l as string}</button>)}</div>
      {value && !to && <FindPerson label="Who would you like to thank?" choose={setTo} among={data.people} />}
      {value && to && <><Facts rows={[["To", to.display_name]]} />
        <label>Your note<textarea rows={2} value={text} onChange={(e) => setText(e.target.value)} placeholder="What did they do?" /></label>{refusal}
        <div className="card-actions"><button disabled={busy || !text.trim() || !data.thanks_left} onClick={send}>Say thank you</button><button onClick={() => setTo(null)}>Someone else</button></div></>}</>
  );
}

function TicketCard({ values, data, done }: Props) {
  const [form, setForm] = useState({ topic: values.topic || "it", title: values.title || "", text: values.text || "", urgent: false });
  const [key] = useState(newKey);
  const { busy, run, refusal } = useSend();
  const send = () => run(async () => {
    const page = await api.post("/api/tickets", { ...form, idempotency_key: key });
    done(`Sent as ${page.mine[0].id}. You should hear back within ${form.urgent ? page.urgent_hours : page.targets[form.topic]} hours.`);
  });
  return (
    <><h3>Raise a ticket</h3>
      <label>About<select value={form.topic} onChange={(e) => setForm({ ...form, topic: e.target.value })}>{Object.entries(data.topics).map(([id, l]) => <option key={id} value={id}>{l as string}</option>)}</select></label>
      <label>Title<input value={form.title} maxLength={120} onChange={(e) => setForm({ ...form, title: e.target.value })} /></label>
      <label>What do you need?<textarea rows={3} value={form.text} onChange={(e) => setForm({ ...form, text: e.target.value })} /></label>
      <label className="card-tick"><input type="checkbox" checked={form.urgent} onChange={(e) => setForm({ ...form, urgent: e.target.checked })} />I cannot work until this is fixed</label>{refusal}
      <div className="card-actions"><button disabled={busy || !form.title.trim() || !form.text.trim()} onClick={send}>Send</button><button onClick={() => done("Not sent.")}>Don't send</button></div></>
  );
}

function ProfileCard() {
  const { go } = useApp();
  const [who, setWho] = useState<any>(null);
  if (!who) return <><h3>Find a colleague</h3><FindPerson label="Whose profile would you like to see?" choose={setWho} /></>;
  return (
    <><h3>{who.display_name}</h3>
      <Facts rows={[["Job", who.title], ["Department", who.department], ["Office", who.city], ["Manager", who.manager_name], ["Email", who.work_email]]} />
      <div className="card-actions"><button onClick={() => go(`people/${who.id}`)}>Open full profile</button><button onClick={() => setWho(null)}>Find someone else</button></div></>
  );
}

function HolidaysCard({ data }: Props) {
  const [days, setDays] = useState<any[]>(data.holidays);
  const { busy, run, refusal } = useSend();
  const choose = (day: string) => run(async () => setDays((await api.post("/api/leave/holidays", { day })).holidays));
  return (
    <><h3>Holidays ahead</h3>
      <ul className="card-list">{days.map((h) => <li key={h.day}><div><b>{h.name}</b><span>{nice(h.day)}</span></div>
        {h.kind === "fixed" ? <span className="tag">Everyone</span> : h.mine ? <span className="tag ok">Chosen</span> : <button disabled={busy} onClick={() => choose(h.day)}>Choose</button>}</li>)}</ul>{refusal}</>
  );
}

export function PolicyList({ data }: { data: any }) {
  const { go } = useApp();
  return <ul className="card-list">{data.policies.map((p: any) => <li key={p.id}><div><b>{p.title}</b><span>{p.signed_at ? "You have signed this" : p.must_sign ? "Waiting for you to sign" : "To read"}</span></div><button onClick={() => go("handbook")}>Open</button></li>)}</ul>;
}

const PoliciesCard = ({ data }: Props) => <><h3>Company policies</h3><PolicyList data={data} /></>;

/** One bill, claimed from the chat. A photo fills the form in; the rules check it, and a person decides. */
function ExpenseCard({ data, done }: Props) {
  const [line, setLine] = useState<any>({ category: data.kinds.find((k: any) => k.id === "meals")?.id || data.kinds[0].id, day: data.today, amount: "", merchant: "", reason: "", quantity: "1", currency: "INR" });
  const [bill, setBill] = useState("");
  const [note, setNote] = useState("");
  const [key] = useState(newKey);
  const { busy, run, refusal } = useSend();
  const kind = data.kinds.find((k: any) => k.id === line.category);
  const set = (f: string) => (e: any) => setLine({ ...line, [f]: e.target.value });
  const attach = (file?: File) => file && run(async () => {
    const body = await readFile(file);
    const kept = await api.post<any>("/api/expenses/receipts", body);
    setLine((l: any) => ({ ...l, receipt_id: kept.id })); setBill(file.name); setNote("");
    if (!file.type.startsWith("image/") || !data.reads_pictures) return;
    const read = await api.post<any>("/api/expenses/receipts/extract", body).catch((e: any) => { setNote(e.message); return null; });
    if (!read) return;
    const f = read.fields;
    setLine((l: any) => ({ ...l, merchant: f.merchant ?? l.merchant, day: f.day ?? l.day, amount: f.amount ?? l.amount, tax_amount: f.tax ?? l.tax_amount, currency: f.currency in data.currencies ? f.currency : l.currency }));
    setNote("Filled in from the bill. Please check every field.");
  });
  const send = () => run(async () => {
    const checked = await api.post<any>("/api/expenses/lines/check", { ...line, others: [] });
    await api.post("/api/expenses/claims", { title: line.merchant || kind.label, trip_id: null, lines: [checked], idempotency_key: key });
    done("Sent. Your manager decides, and you'll hear back here.");
  });
  return (
    <><h3>Claim an expense</h3>
      <label>Photo or PDF of the bill<input type="file" accept="image/png,image/jpeg,application/pdf" onChange={(e) => attach(e.target.files?.[0])} /></label>
      {bill && <p className="muted small">Attached: {bill}. {note}</p>}
      <div className="card-pair"><label>What for<select value={line.category} onChange={set("category")}>{data.kinds.map((k: any) => <option key={k.id} value={k.id}>{k.label}</option>)}</select></label>
        <label>Day<input type="date" max={data.today} value={line.day} onChange={set("day")} /></label></div>
      <div className="card-pair"><label>Amount<input inputMode="decimal" value={line.amount} onChange={set("amount")} /></label>
        <label>Currency<select value={line.currency} onChange={set("currency")}>{Object.keys(data.currencies).map((c) => <option key={c}>{c}</option>)}</select></label></div>
      {kind?.unit && <label>How many {kind.unit}<input inputMode="decimal" value={line.quantity} onChange={set("quantity")} /></label>}
      <label>Paid to<input value={line.merchant} onChange={set("merchant")} /></label>
      <label>Reason, if it is over the limit<input value={line.reason} onChange={set("reason")} /></label>
      {refusal}
      <div className="card-actions"><button className="go" disabled={busy || !line.amount || !line.merchant.trim()} onClick={send}>Send claim</button></div></>
  );
}

/** The latest payslip. Amounts stay hidden until asked for, because a chat window is easy to read over a shoulder. */
function PayslipCard({ data }: Props) {
  const { go } = useApp();
  const [shown, setShown] = useState(false);
  const slip = data.slips[0];
  if (!slip) return <><h3>Payslip</h3><p>You don't have a payslip yet.</p></>;
  const money = (n: number) => shown ? `₹${n.toLocaleString("en-IN")}` : "₹ •••••";
  return (
    <><h3>Payslip for {new Date(`${slip.month}-01T12:00:00`).toLocaleDateString("en-IN", { month: "long", year: "numeric" })}</h3>
      <Facts rows={[["Earned", money(slip.gross)], ["Income tax", money(slip.income_tax)], ["Provident fund", money(slip.pf)], ["Take-home pay", money(slip.net)]]} />
      <div className="card-actions"><button onClick={() => setShown(!shown)}>{shown ? "Hide amounts" : "Show amounts"}</button><button onClick={() => go("pay")}>Open Pay</button></div></>
  );
}

// Which page's data each card reads, and how it is drawn.
const CARDS: Record<string, { from: string; Form: (p: Props) => JSX.Element }> = {
  leave: { from: "/api/leave", Form: LeaveCard },
  checkin: { from: "/api/attendance", Form: CheckInCard },
  attendance: { from: "/api/attendance", Form: AttendanceCard },
  thanks: { from: "/api/together", Form: ThanksCard },
  ticket: { from: "/api/tickets", Form: TicketCard },
  profile: { from: "", Form: ProfileCard },
  holidays: { from: "/api/leave", Form: HolidaysCard },
  expense: { from: "/api/expenses", Form: ExpenseCard },
  payslip: { from: "/api/payroll/mine", Form: PayslipCard },
  policies: { from: "/api/handbook", Form: PoliciesCard },
};

export function ChatCard({ card, onDone }: { card: Card; onDone: (said: string) => void }) {
  const { from, Form } = CARDS[card.kind];
  const [data, setData] = useState<any>(from ? null : {});
  const [error, setError] = useState("");
  const [sent, setSent] = useState(false);
  useEffect(() => { if (from) api.get(from).then(setData).catch((e: any) => setError(e.message)); }, [from]);
  return (
    <div className={`chat-card ${sent ? "sent" : ""}`}>
      <fieldset disabled={sent}>
        {error ? <div className="refusal small">{error}</div> : data ? <Form values={card.values || {}} data={data} done={(said) => { setSent(true); onDone(said); }} /> : <p className="muted">One moment…</p>}
      </fieldset>
      {sent && <div className="card-sent"><Info size={16} aria-hidden /> Your answer was sent to HR Autopilot</div>}
    </div>
  );
}
