import { t as say } from "../languages";
import { useState } from "react";
import { api } from "../api";
import { usePoll } from "../hooks";

// Talent review: results across, room to grow upwards. A person places every name, with a reason.
export default function TalentReview() {
  const [data, reload, error] = usePoll<any>("/api/talent-review", 10000);
  const [open, setOpen] = useState<string | null>(null);
  if (error) return <div className="refusal">{error}</div>;
  if (!data) return <div className="empty">Loading the review…</div>;
  const placed = data.people.filter((p: any) => p.place), todo = data.people.filter((p: any) => !p.place);
  const person = data.people.find((p: any) => p.person_id === open);
  const chip = (p: any) => <button key={p.person_id} className="talent-name" aria-pressed={p.person_id === open} onClick={() => setOpen(p.person_id)}>{p.name}</button>;
  return (
    <>
      <div className="page-head"><h1>{say("Talent review")}</h1><p>For planning conversations about your team. You place each person and say why; AI is not used, and nothing here changes pay. If someone asks what we hold about them, this is included.</p></div>
      {!data.people.length ? <div className="empty">Nobody reports to you, so there is no one to review.</div> : <>
        <div className="talent-split"><div className="talent-grid" role="table" aria-label="Talent grid">
          {Object.entries(data.growth).reverse().map(([g, growth]) => <div key={g} className="talent-row" role="row"><div className="talent-side" role="rowheader">{growth as string}</div>
            {Object.keys(data.results).map((r) => <div key={r} className="talent-box" role="cell"><span className="small muted">{data.next_step[`${r}_${g}`]}</span><div>{placed.filter((p: any) => p.place.results === r && p.place.growth === g).map(chip)}</div></div>)}</div>)}
          <div className="talent-row" role="row"><div />{Object.entries(data.results).map(([r, label]) => <div key={r} className="talent-foot" role="columnheader">{label as string}</div>)}</div></div>
          {person ? <Place key={person.person_id} person={person} data={data} reload={reload} /> : <section className="panel panel-pad"><p className="muted" style={{ margin: 0 }}>Choose a name to place it, or to read why it is there.</p></section>}</div>
        {todo.length > 0 && <section className="panel panel-pad" style={{ marginTop: 16 }}><h2 style={{ margin: "0 0 10px", fontSize: 18 }}>{todo.length} still to place</h2><div className="talent-todo">{todo.map(chip)}</div></section>}</>}
    </>
  );
}

function Place({ person, data, reload }: { person: any; data: any; reload: () => void }) {
  const [form, setForm] = useState({ results: person.place?.results || "", growth: person.place?.growth || "", reason: person.place?.reason || "" });
  const [note, setNote] = useState<[string, string] | null>(null);
  const save = async () => { try { await api.post(`/api/talent-review/${person.person_id}`, form); setNote(["ok", "Saved."]); reload(); } catch (e: any) { setNote(["refusal", e.message]); } };
  const pick = (field: "results" | "growth", label: string) => <label>{label}<select value={form[field]} onChange={(e) => setForm({ ...form, [field]: e.target.value })}><option value="">Choose one</option>{Object.entries(data[field]).map(([id, l]) => <option key={id} value={id}>{l as string}</option>)}</select></label>;
  return (
    <section className="panel panel-pad stack time-fix"><div><h2 style={{ margin: 0, fontSize: 18 }}>{person.name}</h2><div className="small muted">{person.role}{person.place && `. Placed by ${person.place.placed_by}`}</div></div>
      {pick("results", "How do their results look?")}{pick("growth", "How much more could they take on?")}
      <label>What have you seen them do?<input maxLength={300} value={form.reason} onChange={(e) => setForm({ ...form, reason: e.target.value })} /></label>
      {note && <div className={`${note[0]} small`} role="status">{note[1]}</div>}<div><button className="btn primary" disabled={!form.results || !form.growth || !form.reason.trim()} onClick={save}>Save place</button></div></section>
  );
}
