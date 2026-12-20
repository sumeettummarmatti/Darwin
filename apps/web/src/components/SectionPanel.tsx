import { t } from "../languages";
import { useState } from "react";
import { ChevronLeft, ChevronRight, IdCard } from "lucide-react";
import type { User } from "../context";

// The panel beside a page: your own pages under your name, and one menu for each area of the product.
// It lists only pages this person may open. Home, Approvals, Chat and All apps stand alone, so they have no panel.
const SECTIONS: { title: string; pages: string[] }[] = [
  { title: "me", pages: ["profile", "attendance", "hours", "leave", "pay", "expenses", "performance", "one-to-ones", "career", "awards", "letters", "forms", "handbook", "journeys"] },
  { title: "Hiring", pages: ["hiring-pipeline", "interviews", "talent", "workforce", "careers", "joiners"] },
  { title: "People", pages: ["people", "org-chart", "talent-review", "succession", "pay-review", "exit-cases", "exit-tasks"] },
  { title: "Community", pages: ["together", "pulse", "engagement", "grievance", "feedback-insights"] },
  { title: "Insights", pages: ["overview", "reports", "dashboards", "stories"] },
  { title: "Set up", pages: ["workflows", "automations", "policies", "approvals", "state_rules", "access", "people-import"] },
  { title: "Trust", pages: ["governance", "privacy", "audit", "runs"] },
];
const KEY = "hr-panel-closed";

export function SectionPanel({ page, arg, nav, user, go }: { page: string; arg: string | null; nav: { id: string; label: string; icon: any }[]; user: User & { person_id?: string | null }; go: (r: string) => void }) {
  const [closed, setClosed] = useState(() => localStorage.getItem(KEY) === "1");
  const own = page === "people" && !!arg && arg === user.person_id ? "profile" : page;
  const section = SECTIONS.find((s) => s.pages.includes(own));
  if (!section) return null;
  const items = section.pages.map((id) => id === "profile"
    ? (user.person_id && nav.some((p) => p.id === "people") ? { id, label: t("Profile"), icon: IdCard, to: `people/${user.person_id}` } : null)
    : (() => { const p = nav.find((n) => n.id === id); return p ? { ...p, to: id } : null; })()).filter(Boolean) as { id: string; label: string; icon: any; to: string }[];
  if (items.length < 2) return null;
  const mine = section.title === "me";
  const toggle = () => { localStorage.setItem(KEY, closed ? "0" : "1"); setClosed(!closed); };
  return (
    <aside className={`side-panel no-print ${closed ? "closed" : ""}`} aria-label={mine ? "My pages" : t(section.title)}>
      <button className="side-fold" onClick={toggle} aria-expanded={!closed} aria-label={closed ? "Open this menu" : "Fold this menu"}>{closed ? <ChevronRight size={16} /> : <ChevronLeft size={16} />}</button>
      {!closed && (mine
        ? <div className="side-me"><i aria-hidden>{user.name.split(" ").map((w) => w[0]).slice(0, 2).join("")}</i><b>{user.name}</b><span>{user.title}</span>{user.person_id && <span>{user.person_id}</span>}</div>
        : <h2>{t(section.title)}</h2>)}
      <nav aria-label={mine ? "My pages" : t(section.title)}>{items.map((p) => <button key={p.id} className={own === p.id ? "active" : ""} aria-current={own === p.id ? "page" : undefined} title={closed ? p.label : undefined} aria-label={p.label} onClick={() => go(p.to)}><p.icon size={18} />{!closed && <span>{p.label}</span>}</button>)}</nav>
    </aside>
  );
}
