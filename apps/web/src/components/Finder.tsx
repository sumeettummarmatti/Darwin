import { t } from "../languages";
import { useEffect, useRef, useState } from "react";
import { Search } from "lucide-react";
import { FEATURES, findFeatures } from "../features";

type Page = { id: string; label: string; icon: any };

// The search box in the top bar. Only pages this person may open are passed in. Ctrl+K or Cmd+K jumps to it.
export function Finder({ pages, go }: { pages: Page[]; go: (route: string) => void }) {
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState(false);
  const [at, setAt] = useState(0);
  const input = useRef<HTMLInputElement>(null);
  const hits = findFeatures(pages, query).slice(0, 7);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); input.current?.focus(); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const choose = (page?: Page) => {
    if (!page) return;
    go(page.id); setQuery(""); setOpen(false); input.current?.blur();
  };

  return (
    <div className="finder">
      <Search size={16} aria-hidden />
      <input ref={input} value={query} placeholder={t("Find a page or a task")} role="combobox" aria-label={t("Find a page or a task")}
        aria-expanded={open} aria-controls="finder-hits" aria-activedescendant={open && hits[at] ? `finder-${hits[at].id}` : undefined}
        onFocus={() => setOpen(true)} onBlur={() => setOpen(false)}
        onChange={(e) => { setQuery(e.target.value); setAt(0); setOpen(true); }}
        onKeyDown={(e) => {
          if (e.key === "ArrowDown") { e.preventDefault(); setAt(Math.min(at + 1, hits.length - 1)); }
          if (e.key === "ArrowUp") { e.preventDefault(); setAt(Math.max(at - 1, 0)); }
          if (e.key === "Enter") choose(hits[at]);
          if (e.key === "Escape") input.current?.blur();
        }} />
      {open && (
        <div className="finder-hits" id="finder-hits" role="listbox">
          {hits.map((p, i) => (
            <button key={p.id} id={`finder-${p.id}`} role="option" aria-selected={i === at} className={i === at ? "at" : ""} tabIndex={-1}
              onMouseDown={(e) => { e.preventDefault(); choose(p); }}>
              <p.icon size={17} /><span><b>{p.label}</b><span className="muted small">{FEATURES[p.id]?.about}</span></span>
            </button>
          ))}
          {!hits.length && <div className="muted small" style={{ padding: 12 }}>Nothing you can open matches that. Try another word, or ask in Chat.</div>}
        </div>
      )}
    </div>
  );
}
