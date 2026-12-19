import { t as say } from "../languages";
import { useEffect, useMemo, useState } from "react";
import { api } from "../api";
import { useApp } from "../context";

type Node = { id: string; name: string; title: string; department: string; city: string; entity_id: string; entity: string;
  manager_id: string | null; status: string; reports: number };
type View = "people" | "departments" | "positions";
const VIEWS: [View, string][] = [["people", "People"], ["departments", "Departments"], ["positions", "Positions"]];
const initials = (name: string) => name.split(" ").map((w) => w[0]).slice(0, 2).join("");
const count = (n: number, one: string) => `${n} ${n === 1 ? one : `${one}s`}`;

// Three ways to read one set of reporting lines: person by person, department by department, position by position.
export default function OrgChart({ arg }: { arg: string | null }) {
  const { go } = useApp();
  const [data, setData] = useState<{ entities: any[]; nodes: Node[]; me: string | null } | null>(null);
  const [failed, setFailed] = useState(false);
  const [entity, setEntity] = useState(arg || "");
  const [view, setView] = useState<View>("people");
  const [open, setOpen] = useState<Record<string, boolean>>({});
  const [typed, setTyped] = useState("");
  const [found, setFound] = useState<string | null>(null);
  useEffect(() => { api.get("/api/org/chart").then(setData).catch(() => setFailed(true)); }, []);

  const { nodes, roots, children, byId, total } = useMemo(() => {
    const nodes = (data?.nodes || []).filter((n) => !entity || n.entity_id === entity);
    const byId: Record<string, Node> = Object.fromEntries((data?.nodes || []).map((n) => [n.id, n]));
    const shown = new Set(nodes.map((n) => n.id));
    const children: Record<string, Node[]> = {};
    const roots: Node[] = [];
    // In one company's view, someone whose manager sits in another company starts their own branch of the tree.
    for (const n of nodes) n.manager_id && shown.has(n.manager_id) ? (children[n.manager_id] ||= []).push(n) : roots.push(n);
    const total: Record<string, number> = {};
    const add = (n: Node): number => (total[n.id] = (children[n.id] || []).reduce((sum, kid) => sum + 1 + add(kid), 0));
    roots.forEach(add);
    return { nodes, roots, children, byId, total };
  }, [data, entity]);

  // Open the way down from the top to one person.
  const pathTo = (id: string | null) => {
    const path: Record<string, boolean> = {};
    for (let at = id ? byId[id]?.manager_id : null; at && byId[at]; at = byId[at].manager_id) path[at] = true;
    return path;
  };
  useEffect(() => { if (data) { setFound(data.me && nodes.some((n) => n.id === data.me) ? data.me : roots[0]?.id || null); setOpen({ ...Object.fromEntries(roots.slice(0, 1).map((r) => [r.id, true])), ...pathTo(data.me) }); } }, [data, entity]);
  useEffect(() => { if (found) document.getElementById(`org-${found}`)?.scrollIntoView({ block: "nearest", inline: "center" }); }, [found, view]);

  const matches = typed.trim().length < 2 ? [] : nodes.filter((n) => `${n.name} ${n.title} ${n.department}`.toLowerCase().includes(typed.trim().toLowerCase())).slice(0, 6);
  const show = (id: string) => { setView("people"); setOpen({ ...open, ...pathTo(id) }); setFound(id); setTyped(""); };

  const branch = (n: Node) => {
    const kids = children[n.id] || [];
    return (
      <li key={n.id}>
        <div id={`org-${n.id}`} className={`org-card ${n.id === data?.me ? "me" : ""} ${n.id === found ? "found" : ""}`}>
          <button className="org-who" onClick={() => go(`people/${n.id}`)}><i aria-hidden>{initials(n.name)}</i>
            <span><b>{n.name}{n.id === data?.me && " (you)"}</b><span>{n.title}</span><span className="muted">{n.department}, {n.city}</span>{n.status === "pre_joining" && <span className="tag warn">Joining soon</span>}</span></button>
          {kids.length > 0 && <button className="org-open" aria-expanded={!!open[n.id]} onClick={() => setOpen({ ...open, [n.id]: !open[n.id] })}>{open[n.id] ? "Hide" : "Show"} {kids.length} direct, {total[n.id]} in all</button>}
        </div>
        {open[n.id] && kids.length > 0 && <ul>{kids.map(branch)}</ul>}
      </li>
    );
  };

  const departments = [...new Set(nodes.map((n) => n.department))].sort().map((name) => {
    const people = nodes.filter((n) => n.department === name);
    // Led by whoever has the largest team among those whose own manager sits outside the department.
    const lead = people.filter((n) => byId[n.manager_id || ""]?.department !== name).sort((a, b) => total[b.id] - total[a.id])[0] || people[0];
    const titles = [...new Set(people.map((n) => n.title))].sort().map((title) => {
      const held = people.filter((n) => n.title === title);
      return { title, held, above: [...new Set(held.map((n) => byId[n.manager_id || ""]?.title).filter(Boolean))] };
    });
    return { name, people, lead, above: byId[lead.manager_id || ""], titles };
  });

  return (
    <>
      <div className="page-head"><h1>{say("Org chart")}</h1></div>
      <div className="row org-bar">
        <div className="seg" role="group" aria-label="View">{VIEWS.map(([id, label]) => <button key={id} aria-pressed={view === id} className={`btn ${view === id ? "primary" : ""}`} onClick={() => setView(id)}>{label}</button>)}</div>
        <select aria-label="Company" value={entity} onChange={(e) => setEntity(e.target.value)}><option value="">Whole group</option>{(data?.entities || []).map((e) => <option key={e.id} value={e.id}>{e.name}</option>)}</select>
        <div className="org-find"><input aria-label="Find a person, title or department" placeholder="Find a person, title or department" value={typed} onChange={(e) => setTyped(e.target.value)} onKeyDown={(e) => e.key === "Enter" && matches[0] && show(matches[0].id)} />
          {typed.trim().length > 1 && <div className="org-found">{matches.map((n) => <button key={n.id} onClick={() => show(n.id)}><b>{n.name}</b> <span className="muted">{n.title}</span></button>)}{!matches.length && <p className="muted">No match.</p>}</div>}</div>
        <span className="spacer" />
        {view === "people" && <><button className="btn small ghost" onClick={() => setOpen(Object.fromEntries(Object.keys(children).map((id) => [id, true])))}>Open all</button><button className="btn small ghost" onClick={() => setOpen({})}>Close all</button></>}
      </div>
      {failed ? <p className="empty">The org chart could not be loaded. Refresh the page to try again.</p> : !data ? <p className="muted">Loading…</p>
        : !nodes.length ? <p className="empty">No one is placed here yet. HR can load people from Import people.</p>
        : view === "people" ? <div className="panel org-scroll"><ul className="org-tree">{roots.map(branch)}</ul></div>
        : view === "departments" ? <div className="org-units">{departments.map((d) => (
            <section key={d.name} className="panel panel-pad"><h2>{d.name}</h2><p className="muted">{count(d.people.length, "person").replace("persons", "people")}, {count(d.titles.length, "position")}</p>
              <p>Led by <button className="linkish" onClick={() => show(d.lead.id)}>{d.lead.name}</button>{d.above && <>, who reports to {d.above.name} in {d.above.department}</>}</p></section>))}</div>
        : <div className="org-units">{departments.map((d) => (
            <section key={d.name} className="panel panel-pad"><h2>{d.name}</h2>{d.titles.map((t) => (
              <div key={t.title} className="org-post"><b>{t.title}</b> <span className="muted">held by {t.held.length}</span><div className="small muted">{t.above.length ? `Reports to ${t.above.join(" or ")}` : "Top of the chart"}</div></div>))}</section>))}</div>}
    </>
  );
}
