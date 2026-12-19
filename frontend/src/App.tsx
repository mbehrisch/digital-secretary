import { useCallback, useEffect, useState } from "react";
import { Enrol, Login } from "./Login";
import { Account } from "./screens/Account";
import { Calendar } from "./screens/Calendar";
import { Inbox } from "./screens/Inbox";
import { Modules } from "./screens/Modules";
import { Search, SearchBox } from "./screens/Search";
import { ThreadView, Threads } from "./screens/Threads";
import { Today } from "./screens/Today";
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
  const searching = route[0] === "search" && route[1] ? decodeURIComponent(route[1]) : null;
  const account = route[0] === "account";
  const screen: Screen | null =
    searching || account
      ? null
      : (SCREENS.find((s) => s.toLowerCase() === (route[0] ?? "").toLowerCase()) ?? "Today");

  return (
    <div className="shell">
      <nav className="nav" aria-label="Main">
        <div className="brand">
          <span className="logo" aria-hidden="true">
            S
          </span>
          Secretary
        </div>
        <SearchBox key={searching ?? ""} go={go} initial={searching ?? ""} />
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
          <button className="link" onClick={() => go("account")}>
            {me.name}
          </button>
          <button className="link" onClick={onLogout}>
            Log out
          </button>
        </div>
      </nav>
      <main className="main">
        {searching && <Search q={searching} go={go} />}
        {account && <Account me={me} onLoggedOut={onLogout} />}
        {screen === "Inbox" && <Inbox go={go} open={route[1]} />}
        {screen === "Threads" &&
          (route[1] ? <ThreadView id={route[1]} go={go} /> : <Threads go={go} />)}
        {screen === "Modules" && <Modules />}
        {screen === "Today" && <Today go={go} />}
        {screen === "Calendar" && <Calendar go={go} />}
      </main>
    </div>
  );
}
