import { useState } from "react";
import { api, type PasskeyView } from "../api";
import { useLoad, when } from "../util";

type Me = { name: string; email: string };

/** Who is logged in, their passkeys, and logging out on every device. */
export function Account({ me, onLoggedOut }: { me: Me; onLoggedOut: () => void }) {
  const keys = useLoad(() => api.get<PasskeyView[]>("/api/auth/passkeys"), []);
  const [error, setError] = useState<string | null>(null);
  const [removing, setRemoving] = useState<string | null>(null);
  const [removed, setRemoved] = useState(false);

  const run = async (fn: () => Promise<unknown>) => {
    setError(null);
    try {
      await fn();
      keys.reload();
    } catch (e) {
      setError((e as Error).message);
    }
  };

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Account</h1>
          <p className="muted">
            {me.name} · {me.email}
          </p>
        </div>
      </div>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <section className="stack">
        <h2>Passkeys</h2>
        <table className="table">
          <thead>
            <tr>
              <th>Name</th>
              <th>Added</th>
              <th>Last used</th>
              <th aria-label="Actions" />
            </tr>
          </thead>
          <tbody>
            {keys.data?.length === 0 && (
              <tr>
                <td colSpan={4} className="muted">
                  No passkeys yet: you logged in with a code.
                </td>
              </tr>
            )}
            {keys.data?.map((k) => (
              <tr key={k.id}>
                <td>
                  <input
                    aria-label="Passkey name"
                    defaultValue={k.label}
                    placeholder="Unnamed"
                    maxLength={60}
                    onBlur={(e) => {
                      if (e.target.value.trim() !== k.label)
                        run(() =>
                          api.patch(`/api/auth/passkeys/${encodeURIComponent(k.id)}`, {
                            label: e.target.value,
                          }),
                        );
                    }}
                  />
                </td>
                <td>{when(k.created_at)}</td>
                <td>{k.last_used_at ? when(k.last_used_at) : "Never"}</td>
                <td className="right">
                  {removing === k.id ? (
                    <span className="row-wrap">
                      <button
                        className="btn bad"
                        onClick={() =>
                          run(async () => {
                            setRemoving(null);
                            await api.del(`/api/auth/passkeys/${encodeURIComponent(k.id)}`);
                            setRemoved(true);
                          })
                        }
                      >
                        Remove for good
                      </button>
                      <button className="btn" onClick={() => setRemoving(null)}>
                        Keep
                      </button>
                    </span>
                  ) : (
                    <button
                      className="btn"
                      onClick={() => setRemoving(k.id)}
                      disabled={keys.data?.length === 1}
                    >
                      Remove
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="muted small">
          To add a passkey (a new phone or laptop), make a one-time link on the server:{" "}
          <code>python -m app.cli enrol-link --email {me.email}</code>. The app itself cannot add
          one, so a stolen session cannot plant a key. Your only passkey cannot be removed.
        </p>
      </section>
      {removed && (
        <p className="card late" role="status">
          Passkey removed. If the device is lost, a browser on it may still be logged in: log out
          everywhere below.
        </p>
      )}
      <section className="stack" style={{ marginTop: 28 }}>
        <h2>Sessions</h2>
        <p className="muted">
          Lost a device that was logged in? This logs out every browser, this one too.
        </p>
        <div>
          <button
            className="btn"
            onClick={async () => {
              try {
                await api.post("/api/auth/logout-everywhere");
                onLoggedOut();
              } catch (e) {
                setError((e as Error).message);
              }
            }}
          >
            Log out everywhere
          </button>
        </div>
      </section>
    </>
  );
}
