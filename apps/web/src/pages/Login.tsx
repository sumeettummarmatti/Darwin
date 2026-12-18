import { FormEvent, useEffect, useState } from "react";
import { LogIn } from "lucide-react";
import { api } from "../api";
import type { Session } from "../context";

type Account = { id: string; name: string; title: string };

/** Sign-in page. Every account is a synthetic demo user; they all share one demo password. */
export default function Login({ onSignedIn }: { onSignedIn: (s: Session) => void }) {
  const [accounts, setAccounts] = useState<Account[]>([]);
  const [hint, setHint] = useState<string | null>(null);
  const [userId, setUserId] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api.get("/api/auth/accounts")
      .then((r) => { setAccounts(r.accounts); setHint(r.password_hint); setUserId(r.accounts[0]?.id || ""); })
      .catch(() => setError("HR Autopilot is starting. Refresh in a moment."));
  }, []);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      onSignedIn(await api.post<Session>("/api/auth/login", { user_id: userId, password }));
    } catch (err: any) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div style={{ minHeight: "100vh", display: "grid", placeItems: "center", padding: 16 }}>
      <form className="panel panel-pad stack" style={{ width: "100%", maxWidth: 420 }} onSubmit={submit}>
        <div>
          <h2>Sign in to HR Autopilot</h2>
          <p className="small muted" style={{ margin: 0 }}>Demo accounts only. Every person here is fictional.</p>
        </div>
        <label className="stack small" style={{ gap: 4 }}>
          <span>Account</span>
          <select value={userId} onChange={(e) => setUserId(e.target.value)} aria-label="Account">
            {accounts.map((a) => <option key={a.id} value={a.id}>{a.name} — {a.title}</option>)}
          </select>
        </label>
        <label className="stack small" style={{ gap: 4 }}>
          <span>Password</span>
          <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" autoFocus />
        </label>
        {hint && <p className="small muted" style={{ margin: 0 }}>Demo password: <b>{hint}</b></p>}
        {error && <div className="refusal">{error}</div>}
        <button className="btn primary" type="submit" disabled={busy || !userId || !password}><LogIn size={15} /> Sign in</button>
      </form>
    </div>
  );
}
