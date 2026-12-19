import { useCallback, useEffect, useRef, useState } from "react";

/** Loads from the API, with a reload function and optional polling. */
export function useLoad<T>(load: () => Promise<T>, deps: unknown[], pollMs?: number) {
  const [data, setData] = useState<T | undefined>(undefined);
  const [error, setError] = useState<string | null>(null);
  const loadRef = useRef(load);
  loadRef.current = load;

  const reload = useCallback(() => {
    return loadRef
      .current()
      .then((d) => {
        setData(d);
        setError(null);
      })
      .catch((e: Error) => setError(e.message));
  }, []);

  useEffect(() => {
    setData(undefined);
    reload();
  }, deps);

  useEffect(() => {
    if (!pollMs) return;
    const t = setInterval(reload, pollMs);
    return () => clearInterval(t);
  }, [pollMs, reload]);

  return { data, error, reload, setData };
}

const DATE = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", year: "numeric" });
const TIME = new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit" });

/** "19 Dec 2026" for a YYYY-MM-DD date, read as a calendar day (no time zone shift). */
export function day(iso: string | null | undefined): string {
  if (!iso) return "";
  const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
  return DATE.format(new Date(y, m - 1, d));
}

/** "Today 08:12", "Yesterday 16:40" or "12 Dec 2026" for a timestamp. */
export function when(iso: string, now = new Date()): string {
  const t = new Date(iso);
  const start = (x: Date) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
  const days = Math.round((start(now) - start(t)) / 86_400_000);
  if (days === 0) return `Today ${TIME.format(t)}`;
  if (days === 1) return `Yesterday ${TIME.format(t)}`;
  return DATE.format(t);
}

/** Whole days from today (local) to a YYYY-MM-DD date; negative when past. */
export function daysUntil(iso: string, now = new Date()): number {
  const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
  const target = new Date(y, m - 1, d).getTime();
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  return Math.round((target - today) / 86_400_000);
}

export function dueLabel(iso: string, now = new Date()): string {
  const n = daysUntil(iso, now);
  if (n < 0) return `${-n} day${n === -1 ? "" : "s"} overdue`;
  if (n === 0) return "due today";
  if (n === 1) return "due tomorrow";
  return `in ${n} days`;
}

export function todayIso(now = new Date()): string {
  const p = (n: number) => String(n).padStart(2, "0");
  return `${now.getFullYear()}-${p(now.getMonth() + 1)}-${p(now.getDate())}`;
}

/** Hash routes: #/inbox, #/threads/<id>, ... */
export function useRoute(): [string[], (path: string) => void] {
  const parse = () => window.location.hash.replace(/^#\/?/, "").split("/").filter(Boolean);
  const [parts, setParts] = useState<string[]>(parse);
  useEffect(() => {
    const on = () => setParts(parse());
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  const go = useCallback((path: string) => {
    window.location.hash = "/" + path.replace(/^\//, "");
  }, []);
  return [parts, go];
}

export const MODULE_COLOURS: Record<string, string> = {
  taxes: "#2F5BD3",
  general: "#62656D",
  invoicing: "#C2620A",
  crm: "#0F7B6C",
  budget: "#7A4FC2",
  "company-admin": "#A23B72",
};
