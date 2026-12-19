// A fetch stand-in that answers by method and path, and records each call.

type Handler = (body: unknown, init: RequestInit) => unknown;
export type Routes = Record<string, Handler | unknown>;

export function mockFetch(routes: Routes) {
  const calls: { method: string; path: string; body: unknown }[] = [];
  const fn = vi.fn(async (input: string, init: RequestInit = {}) => {
    const method = (init.method ?? "GET").toUpperCase();
    const path = String(input);
    const body =
      typeof init.body === "string" ? JSON.parse(init.body) : (init.body as unknown) ?? undefined;
    calls.push({ method, path, body });
    const key = Object.keys(routes).find((k) => {
      const [m, p] = k.split(" ");
      return m === method && (p === path || (p.endsWith("*") && path.startsWith(p.slice(0, -1))));
    });
    if (!key) return { ok: false, status: 404, json: async () => ({ detail: `no route ${method} ${path}` }) };
    const r = routes[key];
    const data = typeof r === "function" ? (r as Handler)(body, init) : r;
    return { ok: true, status: 200, json: async () => data };
  });
  globalThis.fetch = fn as unknown as typeof fetch;
  return calls;
}
