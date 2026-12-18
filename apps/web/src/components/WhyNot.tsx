import { ShieldOff } from "lucide-react";
import type { PageAccess } from "../context";

const pretty = (role: string) => role.replace(/_/g, " ");

/** "Why can't I see this?" — shown instead of a page the signed-in person's roles don't open. */
export function WhyNot({ access, label, onHome }: { access: PageAccess; label: string; onHome: () => void }) {
  return (
    <section className="panel panel-pad stack" style={{ maxWidth: 640 }}>
      <h2><ShieldOff size={18} style={{ verticalAlign: -3 }} /> Why can't I see this?</h2>
      <p style={{ margin: 0 }}>
        <b>{label}</b> is for {(access.needs_roles || []).map(pretty).join(", ") || "other roles"}.
        Your roles are not on that list, so HR Autopilot hides the page and the server refuses its data too.
      </p>
      <p className="small muted" style={{ margin: 0 }}>
        {access.rule && access.pack
          ? <>Decided by rule <b>{access.rule}</b> in <b>{access.pack}</b> (policies/rbac). HR can change who sees what by publishing a new version of that rule pack.</>
          : <>Set by this page's <code>roles</code> list in the module registry.</>}
      </p>
      <div><button className="btn" onClick={onHome}>Go to my home page</button></div>
    </section>
  );
}
