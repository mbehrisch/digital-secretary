import {
  api,
  type DeadlineView,
  type DraftLine,
  type ReadingStats,
  type Today as TodayData,
} from "../api";
import { day, daysUntil, dueLabel, useLoad, when } from "../util";

const GREETING = new Intl.DateTimeFormat("en-GB", {
  weekday: "long",
  day: "numeric",
  month: "long",
});

export function Today({ go }: { go: (path: string) => void }) {
  const t = useLoad(() => api.get<TodayData>("/api/today"), [], 60_000);
  if (t.error) return <p className="error">{t.error}</p>;
  if (!t.data) return null;
  const { overdue, due_soon, inbox, approvals, to_export, month_cost_usd, monthly_budget_usd } =
    t.data;
  const paused = monthly_budget_usd !== null && month_cost_usd >= monthly_budget_usd;
  const nearBudget =
    !paused && monthly_budget_usd !== null && month_cost_usd >= 0.8 * monthly_budget_usd;
  const { last_backup } = t.data;
  const backupLate = last_backup !== null && daysUntil(last_backup) < -2;
  const nothing =
    overdue.length + due_soon.length + approvals.length + to_export.length + inbox.to_check === 0;

  return (
    <>
      <header className="page-head">
        <div>
          <h1>Today</h1>
          <p className="muted">{GREETING.format(new Date())}</p>
        </div>
        <p className="muted small" title="What Claude cost this month">
          Claude this month: ${month_cost_usd.toFixed(2)}
          {monthly_budget_usd !== null && ` of $${monthly_budget_usd.toFixed(0)}`}
          <br />
          {last_backup ? `Last backup ${day(last_backup)}` : "No backup recorded yet"}
        </p>
      </header>
      {paused && (
        <p className="card late" role="alert">
          The monthly budget for Claude is used up. Reading and drafting are paused until the 1st,
          unless the budget is raised on the server (SECRETARY_MONTHLY_BUDGET_USD).
        </p>
      )}
      {nearBudget && (
        <p className="card warn-card" role="status">
          Claude has used {Math.round((100 * month_cost_usd) / monthly_budget_usd!)}% of this
          month's budget. Reading and drafting pause when it is used up.
        </p>
      )}
      {backupLate && (
        <p className="card late" role="alert">
          The last backup was on {day(last_backup)}. Check the backup timer on the server.
        </p>
      )}
      {nothing && <p className="card">Nothing needs you today.</p>}

      <div className="today">
        {overdue.length > 0 && <Deadlines title="Overdue" rows={overdue} tone="late" go={go} />}

        <section className="card" aria-labelledby="h-inbox">
          <h2 id="h-inbox">Inbox</h2>
          {inbox.to_check === 0 && inbox.being_read === 0 && inbox.failed === 0 ? (
            <p className="muted">Empty.</p>
          ) : (
            <ul className="plain">
              {inbox.to_check > 0 && (
                <li>
                  <button className="link" onClick={() => go("inbox")}>
                    {inbox.to_check} {inbox.to_check === 1 ? "letter" : "letters"} to check
                  </button>
                </li>
              )}
              {inbox.being_read > 0 && (
                <li className="muted">{inbox.being_read} being read by Claude</li>
              )}
              {inbox.failed > 0 && (
                <li>
                  <button className="link error" onClick={() => go("inbox")}>
                    {inbox.failed} could not be read
                  </button>
                </li>
              )}
            </ul>
          )}
        </section>

        {(approvals.length > 0 || to_export.length > 0) && (
          <section className="card" aria-labelledby="h-approve">
            <h2 id="h-approve">Drafts</h2>
            <Drafts rows={approvals} label="to check and approve" go={go} />
            <Drafts rows={to_export} label="approved, to export and send yourself" go={go} />
          </section>
        )}

        <Deadlines title="Next two weeks" rows={due_soon} go={go} />
        <Reading />
      </div>
    </>
  );
}

function Deadlines(props: {
  title: string;
  rows: DeadlineView[];
  tone?: "late";
  go: (path: string) => void;
}) {
  const id = `h-${props.title.replace(/\W+/g, "-").toLowerCase()}`;
  return (
    <section className={`card ${props.tone ?? ""}`} aria-labelledby={id}>
      <h2 id={id}>{props.title}</h2>
      {props.rows.length === 0 && <p className="muted">Nothing due.</p>}
      <ul className="plain">
        {props.rows.map(({ deadline: d, thread_title }) => (
          <li key={d.id}>
            <strong>{day(d.due)}</strong> {d.title}{" "}
            <span className={props.tone ? "error small" : "muted small"}>({dueLabel(d.due)})</span>
            {d.thread_id && (
              <div className="small">
                <button className="link" onClick={() => props.go(`threads/${d.thread_id}`)}>
                  {thread_title}
                </button>
              </div>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}

function Drafts(props: { rows: DraftLine[]; label: string; go: (path: string) => void }) {
  if (props.rows.length === 0) return null;
  return (
    <>
      <h3>
        {props.rows.length} {props.label}
      </h3>
      <ul className="plain">
        {props.rows.map(({ draft, thread_title }) => (
          <li key={draft.id}>
            <button className="link" onClick={() => props.go(`threads/${draft.thread_id}`)}>
              {draft.subject || draft.instructions}
            </button>
            <div className="muted small">
              {thread_title} · {when(draft.updated_at)}
            </div>
          </li>
        ))}
      </ul>
    </>
  );
}

const FIELD: Record<string, string> = {
  thread: "thread",
  module: "module",
  entity: "company or person",
  doc_type: "document type",
  doc_date: "date",
  sender: "sender",
  deadlines: "deadlines",
  references: "references",
  "not read": "not read by Claude",
};

/** How well Claude read the last 30 days: the M2 gate and the parallel run. */
function Reading() {
  const s = useLoad(() => api.get<ReadingStats>("/api/stats/reading?days=30"), []);
  if (!s.data || s.data.received === 0) return null;
  const { accepted, accepted_unchanged, rejected, failed, corrections, cost_usd } = s.data;
  const pct = accepted ? Math.round((100 * accepted_unchanged) / accepted) : 0;
  return (
    <section className="card" aria-labelledby="h-reading">
      <h2 id="h-reading">Reading, last 30 days</h2>
      <p>
        <strong>
          {accepted_unchanged} of {accepted}
        </strong>{" "}
        accepted letters were read right as proposed{accepted ? ` (${pct}%)` : ""}.
      </p>
      {Object.keys(corrections).length > 0 && (
        <p className="muted small">
          You corrected:{" "}
          {Object.entries(corrections)
            .map(([k, n]) => `${FIELD[k] ?? k} ${n}×`)
            .join(", ")}
        </p>
      )}
      <p className="muted small">
        {rejected} rejected · {failed} could not be read · Claude cost ${cost_usd.toFixed(2)}
      </p>
    </section>
  );
}
