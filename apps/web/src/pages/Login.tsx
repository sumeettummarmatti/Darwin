import { Logo } from "../components/Logo";
import { FormEvent, useEffect, useState } from "react";
import { LogIn } from "lucide-react";
import { api } from "../api";
import type { Session } from "../context";

type Account = { id: string; name: string; title: string };
type Mode = "staff" | "work-email" | "first-day";

/** Sign-in page. Staff accounts are synthetic demo users sharing one demo password; a hire signs in with
 *  their own work email and password, which they set on their first day with a one-time code. */
export default function Login({ onSignedIn }: { onSignedIn: (s: Session) => void }) {
  const [mode, setMode] = useState<Mode>("staff");
  const [accounts, setAccounts] = useState<Account[]>([]);
  const [hint, setHint] = useState<string | null>(null);
  const [realMail, setRealMail] = useState(false);
  const [userId, setUserId] = useState("");
  const [email, setEmail] = useState(() => sessionStorage.getItem("first-day-email") || "");   // a new hire coming from their offer page
  const [inbox, setInbox] = useState<any[] | null>(null);
  const [code, setCode] = useState("");
  const [codeSent, setCodeSent] = useState(false);
  const [password, setPassword] = useState("");
  const [note, setNote] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (sessionStorage.getItem("first-day-email")) { setMode("first-day"); sessionStorage.removeItem("first-day-email"); }
    api.get("/api/auth/accounts")
      .then((r) => { setAccounts(r.accounts); setHint(r.password_hint); setRealMail(!!r.real_mail); setUserId(r.accounts[0]?.id || ""); })
      .catch(() => setError("HiRa is starting. Refresh in a moment."));
  }, []);

  function switchTo(next: Mode) {
    setMode(next); setError(null); setNote(null); setPassword(""); setCode(""); setCodeSent(false); setInbox(null);
  }

  async function run(work: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try { await work(); } catch (err: any) { setError(err.message); } finally { setBusy(false); }
  }

  function submit(e: FormEvent) {
    e.preventDefault();
    if (mode === "staff") return run(async () => onSignedIn(await api.post<Session>("/api/auth/login", { user_id: userId, password })));
    if (mode === "work-email") return run(async () => onSignedIn(await api.post<Session>("/api/auth/login", { email, password })));
    if (!codeSent) return run(async () => { setNote((await api.post<any>("/api/auth/first-signin/code", { email })).message); setCodeSent(true); });
    return run(async () => {
      await api.post("/api/auth/first-signin/password", { email, code, password });
      switchTo("work-email");
      setNote("Your password is set. Sign in with your work email.");
    });
  }

  const openInbox = () => run(async () => setInbox((await api.get<any>(`/api/demo/inbox?email=${encodeURIComponent(email)}`)).mails.slice(-1)));
  const newest = inbox?.[0]?.body.match(/code is ([A-Z0-9]+)/)?.[1];
  const ready = mode === "staff" ? userId && password : mode === "work-email" ? email && password : email && (!codeSent || (code && password));
  const label = mode === "first-day" ? (codeSent ? "Set my password" : "Send me a code") : "Sign in";

  return (
    <div style={{ minHeight: "100vh", display: "grid", placeItems: "center", padding: 16 }}>
      <form className="panel panel-pad stack" style={{ width: "100%", maxWidth: 420 }} onSubmit={submit}>
        <div>
          <Logo ink="var(--ink)" height={64} />
          <p style={{ margin: "6px 0 14px" }}>HiRa does the paperwork. People make the decisions.</p>
          <h2>Sign in to HiRa</h2>
          <p className="small muted" style={{ margin: 0 }}>Every person here is fictional.</p>
        </div>
        <div className="row" role="tablist" style={{ gap: 6, flexWrap: "wrap" }}>
          <button type="button" role="tab" aria-selected={mode === "staff"} className={`btn small ${mode === "staff" ? "primary" : ""}`} onClick={() => switchTo("staff")}>Demo staff</button>
          <button type="button" role="tab" aria-selected={mode === "work-email"} className={`btn small ${mode === "work-email" ? "primary" : ""}`} onClick={() => switchTo("work-email")}>Work email</button>
          <button type="button" role="tab" aria-selected={mode === "first-day"} className={`btn small ${mode === "first-day" ? "primary" : ""}`} onClick={() => switchTo("first-day")}>First day here?</button>
        </div>
        {mode === "staff" && <label className="stack small" style={{ gap: 4 }}>
          <span>Account</span>
          <select value={userId} onChange={(e) => setUserId(e.target.value)} aria-label="Account">
            {accounts.map((a) => <option key={a.id} value={a.id}>{a.name} — {a.title}</option>)}
          </select>
        </label>}
        {mode !== "staff" && <label className="stack small" style={{ gap: 4 }}>
          <span>Work email</span>
          <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="username" disabled={codeSent} />
        </label>}
        {mode === "first-day" && codeSent && <label className="stack small" style={{ gap: 4 }}>
          <span>One-time code from your email</span>
          <input value={code} onChange={(e) => setCode(e.target.value)} autoComplete="one-time-code" />
        </label>}
        {(mode !== "first-day" || codeSent) && <label className="stack small" style={{ gap: 4 }}>
          <span>{mode === "first-day" ? "Choose a password" : "Password"}</span>
          <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete={mode === "first-day" ? "new-password" : "current-password"} />
        </label>}
        {mode === "staff" && hint && <p className="small muted" style={{ margin: 0 }}>Demo password: <b>{hint}</b></p>}
        {note && <p className="small" style={{ margin: 0 }}>{note}</p>}
        {mode === "first-day" && codeSent && realMail && <p className="small muted" style={{ margin: 0 }}>
          The code was sent by real email. The people here are invented, so it goes to the team's test inbox. Look in spam too.</p>}
        {mode === "first-day" && codeSent && hint && !realMail && <div className="notice stack small" style={{ gap: 8 }}>
          <span>Demo: these people are invented, so their email is shown here instead of being sent.</span>
          {inbox?.map((m) => <div key={m.at + m.body}><b>{m.subject}</b><div>{m.body}</div></div>)}
          {inbox && !inbox.length && <span>No email has arrived for this address. Check the spelling. Only someone who has accepted an offer has an account.</span>}
          <span className="row" style={{ gap: 6 }}><button type="button" className="btn small" onClick={openInbox}>{inbox ? "Check again" : "Open the pretend inbox"}</button>
            {!!newest && <button type="button" className="btn small primary" onClick={() => setCode(newest)}>Use this code</button>}</span></div>}
        {error && <div className="refusal">{error}</div>}
        {error?.includes("joining day") && hint && <p className="small muted" style={{ margin: 0 }}>Demo: to see that day, sign in under <b>Demo staff</b>, open <b>Demo</b> at the top and press <b>+30 days</b>. Then sign in here again.</p>}
        <button className="btn primary" type="submit" disabled={busy || !ready}><LogIn size={15} /> {label}</button>
      </form>
    </div>
  );
}
