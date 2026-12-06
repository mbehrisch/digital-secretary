import { useEffect, useState } from "react";

export const SCREENS = ["Today", "Inbox", "Threads", "Calendar", "Modules"] as const;
type Screen = (typeof SCREENS)[number];

type Health = { status: string; version: string; store: string };

export function App() {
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
