import { useCallback, useEffect, useState } from "react";
import { Enrol, Login } from "./Login";
import { logout } from "./webauthn";

export const SCREENS = ["Today", "Inbox", "Threads", "Calendar", "Modules"] as const;
type Screen = (typeof SCREENS)[number];

type Health = { status: string; version: string; store: string };
type Me = { name: string; email: string; role: string };

export function App() {
  const [me, setMe] = useState<Me | null | undefined>(undefined);
  const check = useCallback(() => {
    fetch("/api/auth/me", { credentials: "same-origin" })
      .then((r) => (r.ok ? r.json() : null))
      .then(setMe)
      .catch(() => setMe(null));
  }, []);
  useEffect(check, [check]);

  if (me === undefined) return null;
  if (window.location.pathname === "/enrol") return <Enrol onLogin={check} />;
  if (me === null) return <Login onLogin={check} />;
  return <Shell me={me} onLogout={() => logout().then(() => setMe(null))} />;
}

function Shell({ me, onLogout }: { me: Me; onLogout: () => void }) {
  const [screen, setScreen] = useState<Screen>("Today");
  const [health, setHealth] = useState<Health | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    fetch("/api/health")
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))))
      .then(setHealth)
      .catch((e: Error) => setError(e.message));
  }, []);

  return (
    <div className="shell">
      <nav className="nav" aria-label="Main">
        <div className="brand">Secretary</div>
        {SCREENS.map((s) => (
          <button
            key={s}
            className={s === screen ? "nav-item active" : "nav-item"}
            onClick={() => setScreen(s)}
          >
            {s}
          </button>
        ))}
        <div className="nav-foot">
          <span className="muted">{me.name}</span>
          <button className="link" onClick={onLogout}>
            Log out
          </button>
        </div>
      </nav>
      <main className="main">
        <h1>{screen}</h1>
        <p className="muted">
          This screen arrives in a later milestone. The design is in the reviewed mockups.
        </p>
        <section className="card" aria-label="System status">
          <h2>System status</h2>
          {health && (
            <p>
              Backend <strong>{health.status}</strong>, version {health.version}, store{" "}
              {health.store}
            </p>
          )}
          {error && <p className="error">Backend not reachable ({error})</p>}
          {!health && !error && <p className="muted">Checking…</p>}
        </section>
      </main>
    </div>
  );
}
