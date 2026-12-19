import { useEffect, useMemo, useState } from "react";
import { api } from "../api";
import { useApp } from "../context";

type Node = { id: string; name: string; title: string; department: string; city: string; entity_id: string; entity: string;
  manager_id: string | null; status: string; reports: number };

export default function OrgChart({ arg }: { arg: string | null }) {
  const { go } = useApp();
  const [data, setData] = useState<{ entities: any[]; nodes: Node[]; me: string | null } | null>(null);
  const [entity, setEntity] = useState<string>(arg || "");
  const [open, setOpen] = useState<Record<string, boolean>>({});

  useEffect(() => { api.get("/api/org/chart").then(setData).catch(() => setData({ entities: [], nodes: [], me: null })); }, []);

  const { roots, children, byId } = useMemo(() => {
    const nodes = (data?.nodes || []).filter((n) => !entity || n.entity_id === entity);
    const byId: Record<string, Node> = Object.fromEntries((data?.nodes || []).map((n) => [n.id, n]));
    const shown = new Set(nodes.map((n) => n.id));
    const children: Record<string, Node[]> = {};
    const roots: Node[] = [];
    for (const n of nodes) {
      // In one company's view, someone whose manager sits in another company starts their own branch of the tree.
      if (n.manager_id && shown.has(n.manager_id)) (children[n.manager_id] ||= []).push(n);
      else roots.push(n);
    }
    return { roots, children, byId };
  }, [data, entity]);

  // Open the top of the tree and the path to the signed-in person the first time.
  useEffect(() => {
    if (!data) return;
    const start: Record<string, boolean> = {};
    roots.forEach((r) => (start[r.id] = true));
    let cur = data.me ? byId[data.me]?.manager_id : null;
    while (cur && byId[cur]) { start[cur] = true; cur = byId[cur].manager_id; }
    setOpen(start);
  }, [data, entity]);

  const toggle = (id: string) => setOpen({ ...open, [id]: !open[id] });
  const expandAll = (v: boolean) => setOpen(v ? Object.fromEntries(Object.keys(children).map((id) => [id, true])) : {});

  const Branch = ({ n, depth }: { n: Node; depth: number }) => {
    const kids = children[n.id] || [];
    return (
      <div style={{ marginLeft: depth ? 18 : 0, borderLeft: depth ? "1px solid var(--line)" : undefined, paddingLeft: depth ? 10 : 0 }}>
        <div className="row" style={{ padding: "4px 0", gap: 8 }}>
          {kids.length ? <button className="btn" style={{ padding: "0 8px", minWidth: 28 }} onClick={() => toggle(n.id)}>{open[n.id] ? "−" : "+"}</button>
            : <span style={{ display: "inline-block", width: 28 }} />}
          <span>
            <a href={`#/people/${n.id}`} onClick={(e) => { e.preventDefault(); go(`people/${n.id}`); }}><b>{n.name}</b></a>
            {n.id === data?.me && <span className="tag ok" style={{ marginLeft: 6 }}>You</span>}
            {n.status === "pre_joining" && <span className="tag warn" style={{ marginLeft: 6 }}>Joining soon</span>}
            <span className="small muted"> · {n.title} · {n.department} · {n.city}{kids.length ? ` · ${kids.length} direct report${kids.length > 1 ? "s" : ""}` : ""}</span>
            {entity === "" ? null : n.manager_id && !children[n.manager_id]?.includes(n) && byId[n.manager_id] &&
              <span className="small muted"> · reports to {byId[n.manager_id].name} ({byId[n.manager_id].entity})</span>}
          </span>
        </div>
        {open[n.id] && kids.map((k) => <Branch key={k.id} n={k} depth={depth + 1} />)}
      </div>
    );
  };

  return (
    <>
      <div className="page-head">
        <h1>Org chart</h1>
        <p>Who reports to whom. Pick a company to see only its people; open a name to see their team.</p>
      </div>
      <section className="panel panel-pad stack">
        <div className="row" style={{ flexWrap: "wrap", gap: 6 }}>
          <button className={`btn ${entity === "" ? "primary" : ""}`} onClick={() => setEntity("")}>Whole group</button>
          {(data?.entities || []).map((e) => (
            <button key={e.id} className={`btn ${entity === e.id ? "primary" : ""}`} onClick={() => setEntity(e.id)}>{e.name}</button>
          ))}
          <span style={{ flex: 1 }} />
          <button className="btn" onClick={() => expandAll(true)}>Open all</button>
          <button className="btn" onClick={() => expandAll(false)}>Close all</button>
        </div>
        {!data ? <p className="muted">Loading…</p>
          : roots.length ? roots.map((r) => <Branch key={r.id} n={r} depth={0} />)
            : <p className="empty">No one is placed in the org yet. HR can load people from the Import page.</p>}
      </section>
    </>
  );
}
