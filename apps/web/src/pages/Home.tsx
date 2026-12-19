import { ArrowRight } from "lucide-react";
import { useApp } from "../context";
import { FEATURES } from "../features";
import { usePoll } from "../hooks";

type Page = { id: string; label: string; icon: any; group: string };

const TITLES: Record<string, string> = {
  Home: "Every day", Lifecycle: "People and hiring", Voice: "Have your say", Insights: "Numbers", Configure: "Set up", Trust: "Safety and history",
};

// The first screen after signing in: what is waiting for you, then everything you may open, with what it is for.
export default function Home({ pages }: { pages: Page[] }) {
  const { user, go } = useApp();
  const [queue] = usePoll<any[]>("/api/queue?status=open", 3000);
  const mine = (queue || []).filter((q) => q.can_decide);
  const groups = [...new Set(pages.map((p) => p.group))];

  return (
    <>
      <h1>Hello, {user.name.split(" ")[0]}</h1>
      <section className="card home-waiting">
        <h2>{mine.length ? `${mine.length} ${mine.length === 1 ? "decision is" : "decisions are"} waiting for you` : "Nothing is waiting for you"}</h2>
        {mine.slice(0, 3).map((q) => (
          <button key={q.id} className="home-row" onClick={() => go("inbox")}>
            <span>{q.question || q.title}</span><ArrowRight size={16} />
          </button>
        ))}
        {mine.length > 3 && <button className="btn small" onClick={() => go("inbox")}>See all {mine.length}</button>}
      </section>
      {groups.map((group) => (
        <section key={group} className="home-group">
          <h2>{TITLES[group] || group}</h2>
          <div className="home-tiles">
            {pages.filter((p) => p.group === group && p.id !== "home").map((p) => (
              <button key={p.id} className="home-tile" onClick={() => go(p.id)}>
                <p.icon size={20} /><span><b>{p.label}</b><span className="muted small">{FEATURES[p.id]?.about}</span></span>
              </button>
            ))}
          </div>
        </section>
      ))}
    </>
  );
}
