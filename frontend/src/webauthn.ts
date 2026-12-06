// Converts between the server's JSON (base64url strings) and the browser's
// WebAuthn API (ArrayBuffers), so it works on browsers without the JSON helpers.

const toBytes = (s: string) => {
  const b64 = s.replace(/-/g, "+").replace(/_/g, "/").padEnd(Math.ceil(s.length / 4) * 4, "=");
  return Uint8Array.from(atob(b64), (c) => c.charCodeAt(0));
};
const toB64u = (buf: ArrayBuffer | null) =>
  buf
    ? btoa(String.fromCharCode(...new Uint8Array(buf)))
        .replace(/\+/g, "-")
        .replace(/\//g, "_")
        .replace(/=+$/, "")
    : null;

type Json = Record<string, any>;

async function post(path: string, body?: unknown): Promise<Json> {
  const r = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    credentials: "same-origin",
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.detail ?? `HTTP ${r.status}`);
  return data;
}

export async function enrolPasskey(token: string, label: string): Promise<Json> {
  const o = await post("/api/auth/enrol/options", { token });
  const cred = (await navigator.credentials.create({
    publicKey: {
      ...o,
      challenge: toBytes(o.challenge),
      user: { ...o.user, id: toBytes(o.user.id) },
      excludeCredentials: (o.excludeCredentials ?? []).map((c: Json) => ({
        ...c,
        id: toBytes(c.id),
      })),
    } as unknown as PublicKeyCredentialCreationOptions,
  })) as PublicKeyCredential;
  const res = cred.response as AuthenticatorAttestationResponse;
  return post("/api/auth/enrol/verify", {
    token,
    label,
    credential: {
      id: cred.id,
      rawId: toB64u(cred.rawId),
      type: cred.type,
      response: {
        clientDataJSON: toB64u(res.clientDataJSON),
        attestationObject: toB64u(res.attestationObject),
        transports: res.getTransports?.() ?? [],
      },
    },
  });
}

export async function loginWithPasskey(): Promise<Json> {
  const o = await post("/api/auth/login/options");
  const cred = (await navigator.credentials.get({
    publicKey: {
      ...o,
      challenge: toBytes(o.challenge),
      allowCredentials: (o.allowCredentials ?? []).map((c: Json) => ({ ...c, id: toBytes(c.id) })),
    } as unknown as PublicKeyCredentialRequestOptions,
  })) as PublicKeyCredential;
  const res = cred.response as AuthenticatorAssertionResponse;
  return post("/api/auth/login/verify", {
    credential: {
      id: cred.id,
      rawId: toB64u(cred.rawId),
      type: cred.type,
      response: {
        clientDataJSON: toB64u(res.clientDataJSON),
        authenticatorData: toB64u(res.authenticatorData),
        signature: toB64u(res.signature),
        userHandle: toB64u(res.userHandle),
      },
    },
  });
}

export const loginWithCode = (email: string, code: string) =>
  post("/api/auth/login/totp", { email, code });

export const logout = () => post("/api/auth/logout").catch(() => ({}));
