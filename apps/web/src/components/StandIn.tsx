import { useState } from "react";
import { api } from "../api";
import { useApp } from "../context";
import { usePoll } from "../hooks";

// Away for a while? Choose a colleague who can take your everyday approvals.
const day = (d: string) => new Date(d + "T00:00").toLocaleDateString("en-IN", { day: "numeric", month: "long" });

export default function StandIn() {
  const { toast } = useApp();
  const [data, reload] = usePoll<any>("/api/stand-in", 10000);
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState({ stand_in: "", first_day: "", last_day: "" });
  const [error, setError] = useState("");
  if (!data) return null;
  const send = async (url: string, body: object, done: string) => { setError(""); try { await api.post(url, body); toast(done); setOpen(false); reload(); } catch (e: any) { setError(e.message); } };
  return <div className="stand-in small">
    {data.for_me.map((r: any) => <p key={r.id}>You {r.now ? "are standing in" : "will stand in"} for {r.who}, {day(r.first_day)} to {day(r.last_day)}.</p>)}
    {data.mine.map((r: any) => <p key={r.id}>{r.stand_in} {r.now ? "is taking" : "will take"} your leave, attendance and travel approvals, {day(r.first_day)} to {day(r.last_day)}. <button className="btn small ghost" onClick={() => send(`/api/stand-in/${r.id}/end`, {}, "Taken back.")}>Take back</button></p>)}
    {!open && !!data.people.length && <button className="btn small ghost" onClick={() => setOpen(true)}>Away soon? Choose a stand-in</button>}
    {open && <div className="stack panel panel-pad"><b>Choose a stand-in</b><span className="muted">They can decide leave, attendance and travel requests for you, in their own name. Everything else waits for you.</span>
      <label>Stand-in<select value={form.stand_in} onChange={(e) => setForm({ ...form, stand_in: e.target.value })}><option value="">Choose</option>{data.people.map((p: any) => <option key={p.id} value={p.id}>{p.name}</option>)}</select></label>
      <label>First day<input type="date" min={data.today} value={form.first_day} onChange={(e) => setForm({ ...form, first_day: e.target.value })} /></label>
      <label>Last day<input type="date" min={form.first_day || data.today} value={form.last_day} onChange={(e) => setForm({ ...form, last_day: e.target.value })} /></label>
      <div className="row"><button className="btn small primary" disabled={!form.stand_in || !form.first_day || !form.last_day} onClick={() => send("/api/stand-in", form, "Handed over.")}>Hand over</button><button className="btn small ghost" onClick={() => setOpen(false)}>Cancel</button></div></div>}
    {error && <div className="refusal">{error}</div>}</div>;
}
