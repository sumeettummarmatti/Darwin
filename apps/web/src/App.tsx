import { useCallback, useEffect, useMemo, useState } from "react";
import { Blocks as BlocksIcon, BookOpenText, ChevronDown, ChevronRight, Clock3, FileCheck2, Gauge, Home as HomeIcon, Inbox as InboxIcon, Landmark, LayoutList, LogOut, MessagesSquare, RotateCcw, ScanEye, ScrollText, UserSearch } from "lucide-react";
import { api, fmtTime } from "./api";
import { Ctx, PageAccess, Session, User } from "./context";
import { usePoll } from "./hooks";
import Home from "./pages/Home";
import Overview from "./pages/Overview";
import Story from "./pages/Story";
import Runs from "./pages/Runs";
import Inbox from "./pages/Inbox";
import Chat from "./pages/Chat";
import Governance from "./pages/Governance";
import Policies from "./pages/Policies";
import Privacy from "./pages/Privacy";
import Audit from "./pages/Audit";
import Talent from "./pages/Talent";
import Workflows from "./pages/Workflows";
import Login from "./pages/Login";
import { ProviderKey } from "./components/ProviderKey";
import { PageBoundary } from "./components/PageBoundary";
import { Finder } from "./components/Finder";
import { Pip } from "./components/Pip";
import { WhyNot } from "./components/WhyNot";
import { MODULES, NAV_GROUPS, NavGroup } from "./modules";

type NavItem = { id: string; label: string; icon: any; group: NavGroup; order: number };

// Built-in pages. Who sees each one is decided by the rbac pack (page_roles), not here.
// `group` and `order` place them in the menu alongside the module pages from modules.ts.
const PAGES: NavItem[] = [
  { id: "home", label: "Home", icon: HomeIcon, group: "Home", order: 5 },
  { id: "story", label: "Start here", icon: BookOpenText, group: "Home", order: 10 },
  { id: "overview", label: "Dashboard", icon: Gauge, group: "Home", order: 20 },
  { id: "inbox", label: "Approvals", icon: InboxIcon, group: "Home", order: 30 },
  { id: "chat", label: "Chat", icon: MessagesSquare, group: "Home", order: 40 },
  { id: "talent", label: "Fair sourcing", icon: UserSearch, group: "Lifecycle", order: 20 },
  { id: "policies", label: "Rules", icon: FileCheck2, group: "Configure", order: 30 },
  { id: "workflows", label: "Workflows", icon: BlocksIcon, group: "Configure", order: 40 },
  { id: "governance", label: "Safety controls", icon: Landmark, group: "Trust", order: 10 },
  { id: "privacy", label: "Privacy", icon: ScanEye, group: "Trust", order: 20 },
  { id: "audit", label: "History log", icon: ScrollText, group: "Trust", order: 30 },
  { id: "runs", label: "Processes", icon: LayoutList, group: "Trust", order: 40 },
];

// Which menu sections a viewer has folded away, remembered per person in this browser.
// With nothing saved, sections start open on a wide screen and folded on a phone, where the menu sits above the page.
// Storage can be blocked (private mode, strict settings): then the same default applies.
const collapsedKey = (userId: string) => `hr-autopilot.nav.collapsed.${userId}`;
function loadCollapsed(userId: string): string[] {
  const byDefault = window.matchMedia("(max-width: 760px)").matches ? [...NAV_GROUPS] : [];
  try {
    const saved = JSON.parse(window.localStorage.getItem(collapsedKey(userId)) || "null");
    return Array.isArray(saved) ? saved : byDefault;
  } catch {
    return byDefault;
  }
}
function saveCollapsed(userId: string, groups: string[]) {
  try {
    window.localStorage.setItem(collapsedKey(userId), JSON.stringify(groups));
  } catch {
    // Not remembered; the menu still works for this visit.
  }
}

function parseHash(): [string, string | null] {
  const [page, arg] = window.location.hash.replace(/^#\/?/, "").split("/");
  return [page || "story", arg || null];
}

export default function App() {
  const [[page, arg], setRoute] = useState(parseHash());
  const [boot, setBoot] = useState<any>(null);
  // undefined while we ask the server; null when nobody is signed in.
  const [session, setSession] = useState<Session | null | undefined>(undefined);
  const [toastMsg, setToastMsg] = useState<string | null>(null);
  const [queue] = usePoll<any[]>(session ? "/api/queue?status=open" : null, 3000);

  const go = useCallback((route: string) => { window.location.hash = `/${route}`; }, []);
  const toast = useCallback((msg: string) => { setToastMsg(msg); setTimeout(() => setToastMsg(null), 4200); }, []);

  useEffect(() => {
    api.get("/api/auth/me").then((m) => {
      setSession(m.user ? m : null);
      if (m.user && !window.location.hash.replace(/^#\/?/, "")) go(m.home);
    }).catch(() => setSession(null));
    const onSignedOut = () => setSession(null);
    window.addEventListener("setu:signed-out", onSignedOut);
    return () => window.removeEventListener("setu:signed-out", onSignedOut);
  }, [go]);

  const reloadBoot = useCallback(() => {
    api.get("/api/bootstrap").then(setBoot).catch((e) => { if (e.status !== 401) setTimeout(reloadBoot, 1500); });
  }, []);
  const signedInAs = session?.user.id;
  useEffect(() => { if (signedInAs) reloadBoot(); }, [signedInAs, reloadBoot]);
  const [menuOpen, setMenuOpen] = useState(false);          // phones only; the menu is always open on a wide screen
  useEffect(() => setMenuOpen(false), [page]);
  const [collapsed, setCollapsed] = useState<string[]>([]);
  useEffect(() => { if (signedInAs) setCollapsed(loadCollapsed(signedInAs)); }, [signedInAs]);
  const toggleGroup = useCallback((group: string) => {
    if (!signedInAs) return;
    setCollapsed((prev) => {
      const next = prev.includes(group) ? prev.filter((g) => g !== group) : [...prev, group];
      saveCollapsed(signedInAs, next);
      return next;
    });
  }, [signedInAs]);
  useEffect(() => {
    const onHash = () => setRoute(parseHash());
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  // Demo: sign in as another demo user. Pages that act "as Priya" await this before calling the API.
  const setUser = useCallback(async (id: string) => {
    if (signedInAs === id) return;
    setSession(await api.post<Session>("/api/auth/switch", { to: id }));
  }, [signedInAs]);
  const signOut = useCallback(async () => {
    await api.post("/api/auth/logout").catch(() => null);
    setSession(null);
    setBoot(null);
  }, []);

  const users: User[] = boot?.users || [];
  const user = session?.user as User;
  const mine = (queue || []).filter((q) => q.can_decide).length;

  const ctx = useMemo(() => ({ user, users, setUser, session: session as Session, signOut, boot, reloadBoot, go, toast }),
    [user, users, setUser, session, signOut, boot, reloadBoot, go, toast]);

  if (session === undefined) {
    return <div className="empty" style={{ paddingTop: 120 }}>Loading HR Autopilot…</div>;
  }
  if (session === null) {
    return <Login onSignedIn={(s) => { setSession(s); go(s.home); }} />;
  }
  if (!boot) {
    return <div className="empty" style={{ paddingTop: 120 }}>Loading HR Autopilot…</div>;
  }
  const current = session;

  async function advance(days: number) {
    const r = await api.post("/api/clock/advance", { days });
    reloadBoot();
    toast(`Date is now ${fmtTime(r.clock)}.`);
  }
  async function switchTo(id: string) {
    const next = await api.post<Session>("/api/auth/switch", { to: id });
    setSession(next);
    go(next.home);
  }
  async function reset() {
    await api.post("/api/demo/reset");
    reloadBoot();
    toast("Demo reset. Everything is back to the start.");
    go("story");
  }

  // Who sees which page: built-in pages by the rbac pack (session.pages), module pages by their `roles`
  // in modules.ts. HR (full access) sees everything. The server refuses the data behind a hidden page too.
  const access = (id: string): PageAccess => {
    if (current.pages[id]) return current.pages[id];
    const mod = MODULES.find((m) => m.id === id);
    const allowed = current.full_access || !mod?.roles || mod.roles.some((r) => user.roles.includes(r));
    return { allowed, needs_roles: mod?.roles };
  };
  const all: NavItem[] = [...PAGES, ...MODULES];
  const nav = all.filter((p) => access(p.id).allowed);
  // One menu section per group, in NAV_GROUPS order; empty sections (nothing this viewer may open) are left out.
  const sections = NAV_GROUPS
    .map((group) => ({ group, items: nav.filter((p) => p.group === group).sort((a, b) => a.order - b.order) }))
    .filter((s) => s.items.length > 0);
  const known = all.find((p) => p.id === page);
  const refused = known && !access(page).allowed ? access(page) : null;
  const Page = ({ home: Home, overview: Overview, story: Story, runs: Runs, inbox: Inbox, chat: Chat, governance: Governance,
    policies: Policies, privacy: Privacy, audit: Audit, talent: Talent, workflows: Workflows } as Record<string, any>)[page]
    || MODULES.find((m) => m.id === page)?.component || Story;

  return (
    <Ctx.Provider value={ctx}>
      <div className="shell">
        <nav className={`nav ${menuOpen ? "menu-open" : ""}`} aria-label="Main">
          <div className="brand"><span className="wordmark">HR Autopilot</span>
            <button className="menu-button" aria-expanded={menuOpen} onClick={() => setMenuOpen(!menuOpen)}>{menuOpen ? "Close" : "Menu"}</button></div>
          {sections.map(({ group, items }) => {
            // The section holding the open page never folds away, so you can always see where you are.
            const holdsCurrent = items.some((p) => p.id === page);
            const open = holdsCurrent || !collapsed.includes(group);
            const listId = `nav-${group.toLowerCase()}`;
            return (
              <div key={group} className="nav-group">
                <button className="section" onClick={() => toggleGroup(group)} aria-expanded={open} aria-controls={listId}
                  disabled={holdsCurrent} title={holdsCurrent ? "The page you are on is in this section" : undefined}>
                  {open ? <ChevronDown size={14} /> : <ChevronRight size={14} />} {group}
                  {!open && group === "Home" && mine > 0 && <span className="count">{mine}</span>}
                </button>
                {open && (
                  <div id={listId} className="nav-items">
                    {items.map((p) => {
                      const Icon = p.icon;
                      return (
                        <button key={p.id} className={page === p.id ? "active" : ""} onClick={() => go(p.id)} aria-current={page === p.id ? "page" : undefined}>
                          <Icon size={17} /> {p.label}
                          {p.id === "inbox" && mine > 0 && <span className="count">{mine}</span>}
                        </button>
                      );
                    })}
                  </div>
                )}
              </div>
            );
          })}
          <div className="foot">
            Demo data only.<br />AI: <b style={{ color: "#fff" }}>{boot.profile === "groq" ? "Groq" : "built-in simulator"}</b>
          </div>
        </nav>
        <div className="main">
          <header className="topbar">
            <span className="small">Signed in as <b>{user.name}</b> <span className="muted">· {user.title}</span></span>
            {current.demo_switch && (
              <label className="row small" style={{ gap: 8 }} title="For the demo only: sign in as another fictional person without a password">
                <span className="muted">Demo: switch user</span>
                <select value={user.id} onChange={(e) => switchTo(e.target.value)} aria-label="Demo: switch user">
                  {users.map((u) => <option key={u.id} value={u.id}>{u.name} — {u.title}</option>)}
                </select>
              </label>
            )}
            <button className="btn small ghost" onClick={signOut}><LogOut size={14} /> Sign out</button>
            <Finder pages={nav} go={go} />
            <span className="grow" />
            <span className="clock"><Clock3 size={15} /> {fmtTime(boot.clock)}</span>
            <button className="btn small" onClick={() => advance(1)}>+1 day</button>
            <button className="btn small" onClick={() => advance(30)}>+30 days</button>
            <button className="btn small ghost" onClick={reset} title="Start the demo again from scratch, including any rules or workflows made live on screen"><RotateCcw size={14} /> Reset</button>
          </header>
          <main className="content">
            <div style={{ marginBottom: 16 }}><ProviderKey compact onlyRejected={!["story"].includes(page)} /></div>
            <PageBoundary page={page}>
              {refused
                ? <WhyNot access={refused} label={known!.label} onHome={() => go(current.home)} />
                : <Page arg={arg} pages={nav} />}
            </PageBoundary>
          </main>
        </div>
      </div>
      <Pip pages={nav} page={page} waiting={mine} go={go} />
      {toastMsg && <div className="toast" role="status">{toastMsg}</div>}
    </Ctx.Provider>
  );
}
