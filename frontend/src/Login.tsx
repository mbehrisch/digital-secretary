import { useState } from "react";
import { enrolPasskey, loginWithCode, loginWithPasskey } from "./webauthn";

type Props = { onLogin: () => void };

export function Login({ onLogin }: Props) {
  const [error, setError] = useState<string | null>(null);
  const [showCode, setShowCode] = useState(false);
  const [email, setEmail] = useState("");
  const [code, setCode] = useState("");

  const run = (fn: () => Promise<unknown>) => async () => {
    setError(null);
    try {
      await fn();
      onLogin();
    } catch (e) {
      setError((e as Error).message);
    }
  };

  return (
    <div className="center">
      <section className="card login" aria-label="Log in">
        <h1>Secretary</h1>
        <button className="primary" onClick={run(loginWithPasskey)}>
          Log in with passkey
        </button>
        {!showCode && (
          <button className="link" onClick={() => setShowCode(true)}>
            Use a code from the authenticator app
          </button>
        )}
        {showCode && (
          <form
            onSubmit={(e) => {
              e.preventDefault();
              run(() => loginWithCode(email, code))();
            }}
          >
            <label>
              Email
              <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} />
            </label>
            <label>
              Code
              <input
                inputMode="numeric"
                autoComplete="one-time-code"
                value={code}
                onChange={(e) => setCode(e.target.value)}
              />
            </label>
            <button type="submit">Log in with code</button>
          </form>
        )}
        {error && <p className="error">{error}</p>}
      </section>
    </div>
  );
}

export function Enrol({ onLogin }: Props) {
  const token = window.location.hash.slice(1);
  const [label, setLabel] = useState("");
  const [error, setError] = useState<string | null>(null);

  const go = async () => {
    setError(null);
    try {
      await enrolPasskey(token, label);
      window.history.replaceState(null, "", "/");
      onLogin();
    } catch (e) {
      setError((e as Error).message);
    }
  };

  return (
    <div className="center">
      <section className="card login" aria-label="Add a passkey">
        <h1>Add a passkey</h1>
        <p className="muted">This link works once and for 24 hours.</p>
        <label>
          Name for this device
          <input
            placeholder="MacBook, iPhone…"
            value={label}
            onChange={(e) => setLabel(e.target.value)}
          />
        </label>
        <button className="primary" onClick={go} disabled={!token}>
          Create passkey
        </button>
        {error && <p className="error">{error}</p>}
      </section>
    </div>
  );
}
