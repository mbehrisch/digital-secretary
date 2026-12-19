import { useState } from "react";
import { api, type DeadlineView, type ThreadSummary } from "../api";
import { day, daysUntil, dueLabel, todayIso, useLoad } from "../util";

const MONTH = new Intl.DateTimeFormat("en-GB", { month: "long", year: "numeric" });
const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

const iso = (d: Date) => todayIso(d);
const addMonths = (d: Date, n: number) => new Date(d.getFullYear(), d.getMonth() + n, 1);

/** The six weeks (Monday first) that show a month. */
export function monthGrid(first: Date): Date[] {
  const offset = (first.getDay() + 6) % 7; // days since Monday
  const start = new Date(first.getFullYear(), first.getMonth(), 1 - offset);
  return Array.from(
    { length: 42 },
    (_, i) => new Date(start.getFullYear(), start.getMonth(), start.getDate() + i),
  );
}

export function Calendar({ go }: { go: (path: string) => void }) {
  const [month, setMonth] = useState(() => addMonths(new Date(), 0));
  const [view, setView] = useState<"month" | "agenda">("month");
  const grid = monthGrid(month);
  const start = view === "month" ? iso(grid[0]) : todayIso();
  const end = view === "month" ? iso(grid[41]) : iso(addMonths(new Date(), 6));
  const list = useLoad(
    () => api.get<DeadlineView[]>(`/api/deadlines?start=${start}&end=${end}`),
    [start, end],
  );
  const [adding, setAdding] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const setStatus = async (id: string, status: "open" | "done") => {
    setError(null);
    try {
      await api.patch(`/api/deadlines/${id}`, { status });
      list.reload();
    } catch (e) {
      setError((e as Error).message);
    }
  };

  const byDay = new Map<string, DeadlineView[]>();
  for (const row of list.data ?? []) {
    if (row.deadline.status === "cancelled") continue;
    const k = row.deadline.due;
    byDay.set(k, [...(byDay.get(k) ?? []), row]);
  }

  return (
    <>
      <header className="page-head">
        <div>
          <h1>Calendar</h1>
          <p className="muted">Deadlines from your letters and the ones you add.</p>
        </div>
        <div className="row-wrap">
          <button className="btn" onClick={() => setAdding(adding ? null : todayIso())}>
            Add deadline
          </button>
          <FeedButton />
        </div>
      </header>
      {adding && (
        <AddDeadline
          due={adding}
          onDone={() => {
            setAdding(null);
            list.reload();
          }}
        />
      )}
      <div className="row-wrap cal-bar">
        <div className="tabs" role="tablist" aria-label="View">
          {(["month", "agenda"] as const).map((v) => (
            <button
              key={v}
              role="tab"
              aria-selected={view === v}
              className={view === v ? "tab active" : "tab"}
              onClick={() => setView(v)}
            >
              {v === "month" ? "Month" : "Next six months"}
            </button>
          ))}
        </div>
        {view === "month" && (
          <div className="row-wrap">
            <button
              className="icon"
              aria-label="Previous month"
              onClick={() => setMonth(addMonths(month, -1))}
            >
              ‹
            </button>
            <h2 className="cal-title" aria-live="polite">
              {MONTH.format(month)}
            </h2>
            <button
              className="icon"
              aria-label="Next month"
              onClick={() => setMonth(addMonths(month, 1))}
            >
              ›
            </button>
            <button className="btn" onClick={() => setMonth(addMonths(new Date(), 0))}>
              This month
            </button>
          </div>
        )}
      </div>
      {list.error && <p className="error">{list.error}</p>}
      {error && <p className="error">{error}</p>}

      {view === "month" ? (
        <div className="cal" role="grid" aria-label={MONTH.format(month)}>
          {WEEKDAYS.map((w) => (
            <div key={w} className="cal-wd" role="columnheader">
              {w}
            </div>
          ))}
          {grid.map((d) => {
            const k = iso(d);
            const rows = byDay.get(k) ?? [];
            const cls = [
              "cal-day",
              d.getMonth() !== month.getMonth() ? "other" : "",
              k === todayIso() ? "today" : "",
            ].join(" ");
            return (
              <div key={k} className={cls} role="gridcell" aria-label={day(k)}>
                <button
                  className="cal-num"
                  title="Add a deadline on this day"
                  onClick={() => setAdding(k)}
                >
                  {d.getDate()}
                </button>
                {rows.map(({ deadline: dl, thread_title }) => (
                  <button
                    key={dl.id}
                    className={`cal-ev ${dl.status === "done" ? "done" : daysUntil(dl.due) < 0 ? "late" : ""}`}
                    title={thread_title ? `${dl.title} · ${thread_title}` : dl.title}
                    onClick={() => dl.thread_id && go(`threads/${dl.thread_id}`)}
                  >
                    {dl.title}
                  </button>
                ))}
              </div>
            );
          })}
        </div>
      ) : (
        <Agenda rows={list.data ?? []} setStatus={setStatus} />
      )}
      {view === "month" && (
        <section className="stack cal-month-list" aria-label="Deadlines this month">
          <Agenda
            rows={(list.data ?? []).filter(
              (r) => r.deadline.due.slice(0, 7) === iso(month).slice(0, 7),
            )}
            setStatus={setStatus}
          />
        </section>
      )}
    </>
  );
}

function Agenda(props: {
  rows: DeadlineView[];
  setStatus: (id: string, s: "open" | "done") => void;
}) {
  const rows = props.rows
    .filter((r) => r.deadline.status !== "cancelled")
    .sort((a, b) => a.deadline.due.localeCompare(b.deadline.due));
  if (rows.length === 0) return <p className="muted">No deadlines in this period.</p>;
  return (
    <table className="table">
      <thead>
        <tr>
          <th scope="col">Due</th>
          <th scope="col">What</th>
          <th scope="col">Thread</th>
          <th scope="col">
            <span className="visually-hidden">Done</span>
          </th>
        </tr>
      </thead>
      <tbody>
        {rows.map(({ deadline: d, thread_title }) => (
          <tr key={d.id} className={d.status === "done" ? "done-row" : ""}>
            <td className={d.status === "open" && daysUntil(d.due) <= 7 ? "due-soon" : ""}>
              {day(d.due)}
              {d.status === "open" && <div className="muted small">{dueLabel(d.due)}</div>}
            </td>
            <td className={d.status === "done" ? "done" : ""}>{d.title}</td>
            <td>
              {d.thread_id ? (
                <a href={`#/threads/${d.thread_id}`}>{thread_title}</a>
              ) : (
                <span className="muted">none</span>
              )}
            </td>
            <td>
              <label className="check">
                <input
                  type="checkbox"
                  checked={d.status === "done"}
                  onChange={(e) => props.setStatus(d.id, e.target.checked ? "done" : "open")}
                />
                Done
              </label>
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function AddDeadline({ due: initial, onDone }: { due: string; onDone: () => void }) {
  const threads = useLoad(() => api.get<ThreadSummary[]>("/api/threads?status=open"), []);
  const [title, setTitle] = useState("");
  const [due, setDue] = useState(initial);
  const [threadId, setThreadId] = useState("");
  const [error, setError] = useState<string | null>(null);
  return (
    <form
      className="card grid2"
      onSubmit={async (e) => {
        e.preventDefault();
        try {
          await api.post("/api/deadlines", { title, due, thread_id: threadId || null });
          onDone();
        } catch (err) {
          setError((err as Error).message);
        }
      }}
    >
      <label className="span2">
        What is due
        <input value={title} onChange={(e) => setTitle(e.target.value)} required />
      </label>
      <label>
        Due
        <input type="date" value={due} onChange={(e) => setDue(e.target.value)} required />
      </label>
      <label>
        Thread
        <select value={threadId} onChange={(e) => setThreadId(e.target.value)}>
          <option value="">None</option>
          {threads.data?.map(({ thread }) => (
            <option key={thread.id} value={thread.id}>
              {thread.title}
            </option>
          ))}
        </select>
      </label>
      {error && <p className="error span2">{error}</p>}
      <div className="span2 row-wrap">
        <button className="btn pri" type="submit" disabled={!title.trim() || !due}>
          Add deadline
        </button>
        <button className="btn" type="button" onClick={onDone}>
          Cancel
        </button>
      </div>
    </form>
  );
}

/** The private ICS feed: a new URL each time, shown once. */
function FeedButton() {
  const [url, setUrl] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState(false);
  return (
    <>
      <button className="btn" onClick={() => setOpen(!open)} aria-expanded={open}>
        Subscribe in your calendar
      </button>
      {open && (
        <div className="card feed" role="dialog" aria-label="Calendar feed">
          <p>
            Your calendar app can subscribe to your open deadlines. The link works only over the
            VPN. Making a new link stops the old one.
          </p>
          {url ? (
            <>
              <input
                readOnly
                value={url}
                onFocus={(e) => e.target.select()}
                aria-label="Feed URL"
              />
              <div className="row-wrap">
                <button className="btn" onClick={() => navigator.clipboard?.writeText(url)}>
                  Copy
                </button>
                <span className="muted small">Shown once. Keep it private.</span>
              </div>
            </>
          ) : (
            <button
              className="btn pri"
              onClick={async () => {
                try {
                  setUrl((await api.post<{ url: string }>("/api/calendar/feed")).url);
                } catch (e) {
                  setError((e as Error).message);
                }
              }}
            >
              Make a new link
            </button>
          )}
          {error && <p className="error">{error}</p>}
        </div>
      )}
    </>
  );
}
