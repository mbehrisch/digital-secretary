import { useCallback, useEffect, useState } from "react";
import { Enrol, Login } from "./Login";
import { Inbox } from "./screens/Inbox";
import { Modules } from "./screens/Modules";
import { ThreadView, Threads } from "./screens/Threads";
import { useRoute } from "./util";
import { logout } from "./webauthn";

export const SCREENS = ["Today", "Inbox", "Threads", "Calendar", "Modules"] as const;
type Screen = (typeof SCREENS)[number];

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
  const [route, go] = useRoute();
  const screen: Screen =
    SCREENS.find((s) => s.toLowerCase() === (route[0] ?? "").toLowerCase()) ?? "Today";

  return (
    <div className="shell">
      <nav className="nav" aria-label="Main">
        <div className="brand">
          <span className="logo" aria-hidden="true">
            S
          </span>
          Secretary
        </div>
        {SCREENS.map((s) => (
          <button
            key={s}
            className={s === screen ? "nav-item active" : "nav-item"}
            aria-current={s === screen ? "page" : undefined}
            onClick={() => go(s.toLowerCase())}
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
        {screen === "Inbox" && <Inbox go={go} />}
        {screen === "Threads" &&
          (route[1] ? <ThreadView id={route[1]} go={go} /> : <Threads go={go} />)}
        {screen === "Modules" && <Modules />}
        {(screen === "Today" || screen === "Calendar") && <Placeholder name={screen} />}
      </main>
    </div>
  );
}

function Placeholder({ name }: { name: string }) {
  return (
    <>
      <h1>{name}</h1>
      <p className="muted">This screen arrives with milestone 3.</p>
    </>
  );
}
