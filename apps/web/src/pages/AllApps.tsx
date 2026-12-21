import { AppPicture } from "../components/AppPicture";
import { t as say } from "../languages";
import { useState } from "react";
import { useApp } from "../context";
import { FEATURES, findFeatures } from "../features";

// Every page this person may open, in one place, with a box to narrow it down.
type Page = { id: string; label: string; icon: any; group: string };
const TITLES: Record<string, string> = { Home: "Every day", Lifecycle: "People and hiring", Voice: "Have your say", Insights: "Numbers", Configure: "Set up", Trust: "Safety and history" };

export default function AllApps({ pages }: { pages: Page[] }) {
  const { go } = useApp();
  const [typed, setTyped] = useState("");
  const shown = findFeatures(pages.filter((p) => p.id !== "apps" && p.id !== "home"), typed);
  return (
    <>
      <div className="page-head"><h1>{say("All apps")}</h1></div>
      <div className="time-fix" style={{ maxWidth: 420, marginBottom: 24 }}><input autoFocus aria-label="Find an app" placeholder="Find an app" value={typed} onChange={(e) => setTyped(e.target.value)} onKeyDown={(e) => e.key === "Enter" && shown[0] && go(shown[0].id)} /></div>
      {!shown.length && <div className="empty">No app matches that. Try another word, or ask Pip.</div>}
      {Object.keys(TITLES).map((group) => { const items = shown.filter((p) => p.group === group); return items.length > 0 && (
        <section key={group} className="app-group"><h2>{TITLES[group]}</h2><div className="app-grid">{items.map((p) => (
          <button key={p.id} className={`app-tile tint-${group.toLowerCase()}`} title={FEATURES[p.id]?.about} onClick={() => go(p.id)}><i><AppPicture page={p} /></i><span>{p.label}</span></button>))}</div></section>); })}
    </>
  );
}
