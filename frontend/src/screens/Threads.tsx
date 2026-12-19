import { useEffect, useState } from "react";
import {
  api,
  type ChecklistItem,
  type Deadline,
  originalUrl,
  type Entity,
  type Module,
  type Thread,
  type ThreadDetail,
  type ThreadStatus,
  type ThreadSummary,
} from "../api";
import { ChatPanel } from "./Chat";
import { DraftsPanel } from "./Drafts";
import { MODULE_COLOURS, day, dueLabel, daysUntil, useLoad, when } from "../util";

const STATUS_LABEL: Record<ThreadStatus, string> = {
  open: "Open",
  waiting: "Waiting on others",
  closed: "Closed",
};

export function Threads({ go }: { go: (path: string) => void }) {
  const [status, setStatus] = useState<ThreadStatus | "">("open");
  const list = useLoad(
    () => api.get<ThreadSummary[]>(`/api/threads${status ? `?status=${status}` : ""}`),
    [status],
  );
  const modules = useLoad(() => api.get<Module[]>("/api/modules"), []);
  const entities = useLoad(() => api.get<Entity[]>("/api/entities"), []);
  const [creating, setCreating] = useState(false);
  const [forWhom, setForWhom] = useState("");
  const [module, setModule] = useState("");
  const shown = (list.data ?? []).filter(
    ({ thread }) =>
      (!forWhom || (thread.entity_id ?? "none") === forWhom) &&
      (!module || thread.module === module),
  );

  return (
    <>
      <header className="page-head">
        <div>
          <h1>Threads</h1>
          <p className="muted">One thread per matter: its letters, deadlines and drafts.</p>
        </div>
        <button className="btn" onClick={() => setCreating(!creating)}>
          New thread
        </button>
      </header>
      {creating && modules.data && entities.data && (
        <NewThread
          modules={modules.data}
          entities={entities.data}
          onCreated={(t) => go(`threads/${t.id}`)}
        />
      )}
      <div className="tabs" role="tablist" aria-label="Thread status">
        {(["open", "waiting", "closed", ""] as const).map((s) => (
          <button
            key={s || "all"}
            role="tab"
            aria-selected={status === s}
            className={status === s ? "tab active" : "tab"}
            onClick={() => setStatus(s)}
          >
            {s ? STATUS_LABEL[s] : "All"}
          </button>
        ))}
      </div>
      <div className="row-wrap filters">
        <label>
          For{" "}
          <select value={forWhom} onChange={(e) => setForWhom(e.target.value)}>
            <option value="">Everyone</option>
            {entities.data?.map((e) => (
              <option key={e.id} value={e.id}>
                {e.name}
              </option>
            ))}
            <option value="none">Not set</option>
          </select>
        </label>
        <label>
          Module{" "}
          <select value={module} onChange={(e) => setModule(e.target.value)}>
            <option value="">All</option>
            {modules.data?.map((m) => (
              <option key={m.id} value={m.id}>
                {m.name}
              </option>
            ))}
          </select>
        </label>
      </div>
      {list.error && <p className="error">{list.error}</p>}
      {list.data && shown.length === 0 && <p className="muted">No threads here yet.</p>}
      <table className="table">
        <thead>
          <tr>
            <th scope="col">Thread</th>
            <th scope="col">Module</th>
            <th scope="col">For</th>
            <th scope="col">Items</th>
            <th scope="col">Next deadline</th>
          </tr>
        </thead>
        <tbody>
          {shown.map(({ thread, items, open_deadlines, next_due }) => (
            <tr key={thread.id}>
              <td>
                <a href={`#/threads/${thread.id}`}>{thread.title}</a>
              </td>
              <td>
                <span
                  className="dot"
                  style={{
                    background: MODULE_COLOURS[thread.module] ?? "#62656D",
                  }}
                />
                {modules.data?.find((m) => m.id === thread.module)?.name ?? thread.module}
              </td>
              <td>{entities.data?.find((e) => e.id === thread.entity_id)?.name ?? ""}</td>
              <td>{items}</td>
              <td>
                {next_due ? (
                  <span className={daysUntil(next_due) <= 7 ? "due-soon" : ""}>
                    {day(next_due)} <span className="muted small">({dueLabel(next_due)})</span>
                    {open_deadlines > 1 && (
                      <span className="muted small"> +{open_deadlines - 1}</span>
                    )}
                  </span>
                ) : (
                  <span className="muted">none</span>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </>
  );
}

function NewThread(props: {
  modules: Module[];
  entities: Entity[];
  onCreated: (t: Thread) => void;
}) {
  const [title, setTitle] = useState("");
  const [module, setModule] = useState(props.modules[0]?.id ?? "general");
  const [entityId, setEntityId] = useState("");
  const [template, setTemplate] = useState("");
  const [error, setError] = useState<string | null>(null);
  const templates = props.modules.find((m) => m.id === module)?.thread_templates ?? [];
  const pickTemplate = (id: string) => {
    setTemplate(id);
    const t = templates.find((x) => x.id === id);
    if (t?.title && !title.trim()) {
      const entity = props.entities.find((e) => e.id === entityId)?.name ?? "";
      setTitle(
        t.title
          .replace("{entity}", entity)
          .replace("{year}", String(new Date().getFullYear()))
          .replace(/\s*\(\)\s*$/, ""),
      );
    }
  };
  return (
    <form
      className="card grid2"
      onSubmit={async (e) => {
        e.preventDefault();
        try {
          props.onCreated(
            await api.post<Thread>("/api/threads", {
              title,
              module,
              entity_id: entityId || null,
              template: template || null,
            }),
          );
        } catch (err) {
          setError((err as Error).message);
        }
      }}
    >
      <label className="span2">
        Title
        <input value={title} onChange={(e) => setTitle(e.target.value)} required />
      </label>
      <label>
        Module
        <select
          value={module}
          onChange={(e) => {
            setModule(e.target.value);
            setTemplate("");
          }}
        >
          {props.modules.map((m) => (
            <option key={m.id} value={m.id}>
              {m.name}
            </option>
          ))}
        </select>
      </label>
      <label>
        For
        <select value={entityId} onChange={(e) => setEntityId(e.target.value)}>
          <option value="">Nobody in particular</option>
          {props.entities.map((x) => (
            <option key={x.id} value={x.id}>
              {x.name}
            </option>
          ))}
        </select>
      </label>
      {templates.length > 0 && (
        <label className="span2">
          Template
          <select value={template} onChange={(e) => pickTemplate(e.target.value)}>
            <option value="">None</option>
            {templates.map((t) => (
              <option key={t.id} value={t.id}>
                {t.name} ({t.checklist.length} steps)
              </option>
            ))}
          </select>
        </label>
      )}
      {error && <p className="error span2">{error}</p>}
      <div className="span2">
        <button className="btn pri" type="submit" disabled={!title.trim()}>
          Create thread
        </button>
      </div>
    </form>
  );
}

type Entry = { at: string; kind: string; node: React.ReactNode };

export function ThreadView({ id, go }: { id: string; go: (path: string) => void }) {
  const detail = useLoad(() => api.get<ThreadDetail>(`/api/threads/${id}`), [id]);
  const [error, setError] = useState<string | null>(null);
  if (detail.error) return <p className="error">{detail.error}</p>;
  if (!detail.data) return null;
  const { thread, items, documents, deadlines, drafts, contacts, facts, references } = detail.data;

  const save = async (changes: Partial<Thread>) => {
    try {
      await api.patch(`/api/threads/${id}`, changes);
      detail.reload();
    } catch (e) {
      setError((e as Error).message);
    }
  };
  const setStatus = (status: ThreadStatus) => save({ status });

  const timeline: Entry[] = [
    ...items.map((i) => ({
      at: i.received_at,
      kind: "Letter",
      node: (
        <>
          <strong>{i.title}</strong>
          {i.cover_sheet.summary && <p>{i.cover_sheet.summary}</p>}
          <ul className="plain inline">
            {documents
              .filter((d) => d.item_id === i.id)
              .map((d) => (
                <li key={d.id}>
                  <a href={originalUrl(d.id)} target="_blank" rel="noopener noreferrer">
                    {d.filename}
                  </a>
                </li>
              ))}
          </ul>
          <MoveLetter
            itemId={i.id}
            threadId={thread.id}
            onMoved={(to) => go(`threads/${to}`)}
            onError={setError}
          />
        </>
      ),
    })),
  ].sort((a, b) => b.at.localeCompare(a.at));

  return (
    <>
      <p>
        <button className="link" onClick={() => go("threads")}>
          ← All threads
        </button>
      </p>
      <header className="page-head">
        <div>
          <Title key={thread.id} value={thread.title} onSave={(title) => save({ title })} />
          <p className="muted">
            <span
              className="dot"
              style={{ background: MODULE_COLOURS[thread.module] ?? "#62656D" }}
            />
            {thread.module} · {STATUS_LABEL[thread.status]} · since {day(thread.created_at)}
          </p>
        </div>
        <div className="row-wrap">
          <a
            className="btn"
            href={`/api/threads/${thread.id}/dossier`}
            download
            title="The letters, deadlines, references and approved replies, to pass on yourself"
          >
            Download as .zip
          </a>
          {thread.status !== "closed" && (
            <button className="btn" onClick={() => setStatus("closed")}>
              Close thread
            </button>
          )}
          {thread.status === "open" && (
            <button className="btn" onClick={() => setStatus("waiting")}>
              Mark waiting
            </button>
          )}
          {thread.status !== "open" && (
            <button className="btn" onClick={() => setStatus("open")}>
              Reopen
            </button>
          )}
        </div>
      </header>
      {error && <p className="error">{error}</p>}
      <div className="split">
        <div className="stack list">
          <DraftsPanel threadId={thread.id} drafts={drafts} onChange={detail.reload} />
          <section className="stack" aria-labelledby="h-timeline">
            <h2 id="h-timeline">Letters</h2>
            {timeline.length === 0 && <p className="muted">Nothing in this thread yet.</p>}
            {timeline.map((e, i) => (
              <article className="card" key={i}>
                <div className="meta muted">
                  <span className="chip">{e.kind}</span>
                  {when(e.at)}
                </div>
                {e.node}
              </article>
            ))}
          </section>
        </div>
        <aside className="stack side">
          <ChatPanel threadId={thread.id} />
          <Notes key={thread.id} value={thread.summary} onSave={(summary) => save({ summary })} />
          <Steps steps={thread.checklist} onChange={(checklist) => save({ checklist })} />
          <ThreadDeadlines
            threadId={thread.id}
            deadlines={deadlines}
            onChange={detail.reload}
            onError={setError}
          />
          {contacts.length > 0 && (
            <section className="card" aria-labelledby="h-contacts">
              <h2 id="h-contacts">With</h2>
              <ul className="plain">
                {contacts.map((c) => (
                  <li key={c.id}>
                    {c.name}
                    {c.organisation && c.organisation !== c.name && (
                      <span className="muted"> · {c.organisation}</span>
                    )}
                  </li>
                ))}
              </ul>
            </section>
          )}
          {references.length > 0 && (
            <section className="card" aria-labelledby="h-references">
              <h2 id="h-references">References</h2>
              <p className="muted small">Quote these in a reply.</p>
              <ul className="plain">
                {references.map((r) => (
                  <li key={r.id} className="ref">
                    <span className="chip">{r.kind}</span> <code>{r.value}</code>
                    {r.label && <span className="muted"> · {r.label}</span>}{" "}
                    <CopyButton text={r.value} label={`Copy ${r.kind}`} />
                  </li>
                ))}
              </ul>
            </section>
          )}
          {facts.length > 0 && (
            <section className="card" aria-labelledby="h-facts">
              <h2 id="h-facts">Known facts</h2>
              <ul className="plain">
                {facts.map((f) => (
                  <li key={f.id}>{f.statement}</li>
                ))}
              </ul>
            </section>
          )}
        </aside>
      </div>
    </>
  );
}

function CopyButton({ text, label }: { text: string; label: string }) {
  const [done, setDone] = useState(false);
  return (
    <button
      type="button"
      className="link small"
      aria-label={label}
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(text);
          setDone(true);
          setTimeout(() => setDone(false), 1500);
        } catch {
          // Clipboard needs a secure context; the value stays selectable.
        }
      }}
    >
      {done ? "Copied" : "Copy"}
    </button>
  );
}

/** Files a letter in another thread, for when it was filed in the wrong one. */
function MoveLetter({
  itemId,
  threadId,
  onMoved,
  onError,
}: {
  itemId: string;
  threadId: string;
  onMoved: (threadId: string) => void;
  onError: (message: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const [to, setTo] = useState("");
  const threads = useLoad(
    () => (open ? api.get<ThreadSummary[]>("/api/threads") : Promise.resolve([])),
    [open],
  );
  if (!open)
    return (
      <button className="link small" onClick={() => setOpen(true)}>
        Move to another thread
      </button>
    );
  const others = (threads.data ?? []).filter((t) => t.thread.id !== threadId);
  return (
    <form
      className="row-wrap"
      onSubmit={async (e) => {
        e.preventDefault();
        if (!to) return;
        try {
          await api.post(`/api/items/${itemId}/move`, { thread_id: to });
          onMoved(to);
        } catch (err) {
          onError((err as Error).message);
        }
      }}
    >
      <select aria-label="Move to thread" value={to} onChange={(e) => setTo(e.target.value)}>
        <option value="">Choose a thread</option>
        {others.map((t) => (
          <option key={t.thread.id} value={t.thread.id}>
            {t.thread.title}
          </option>
        ))}
      </select>
      <button type="submit" className="btn" disabled={!to}>
        Move
      </button>
      <button type="button" className="link" onClick={() => setOpen(false)}>
        Cancel
      </button>
    </form>
  );
}

/** The thread's checklist: tick, add and remove steps. */
function Steps({
  steps,
  onChange,
}: {
  steps: ChecklistItem[];
  onChange: (steps: ChecklistItem[]) => void;
}) {
  const [text, setText] = useState("");
  // Every change sends the whole list, so build each one on the latest list,
  // not on the thread as last loaded: two quick clicks must not undo each other.
  const [local, setLocal] = useState(steps);
  useEffect(() => setLocal(steps), [steps]);
  const change = (next: ChecklistItem[]) => {
    setLocal(next);
    onChange(next);
  };
  return (
    <section className="card" aria-labelledby="h-steps">
      <h2 id="h-steps">
        Steps{" "}
        {local.length > 0 && (
          <span className="muted small">
            {local.filter((c) => c.done).length} of {local.length}
          </span>
        )}
      </h2>
      <ul className="plain">
        {local.map((c, i) => (
          <li key={i} className="step">
            <label className="check">
              <input
                type="checkbox"
                checked={c.done}
                onChange={(e) =>
                  change(local.map((x, j) => (j === i ? { ...x, done: e.target.checked } : x)))
                }
              />
              <span className={c.done ? "done" : ""}>{c.text}</span>
            </label>
            <button
              className="link small muted"
              aria-label={`Remove step: ${c.text}`}
              onClick={() => change(local.filter((_, j) => j !== i))}
            >
              ×
            </button>
          </li>
        ))}
      </ul>
      <form
        className="row-wrap"
        onSubmit={(e) => {
          e.preventDefault();
          const t = text.trim();
          if (!t) return;
          change([...local, { text: t, done: false }]);
          setText("");
        }}
      >
        <input
          aria-label="New step"
          placeholder="Add a step"
          value={text}
          maxLength={300}
          onChange={(e) => setText(e.target.value)}
        />
        <button type="submit" className="btn" aria-label="Add step" disabled={!text.trim()}>
          Add
        </button>
      </form>
    </section>
  );
}

/** The thread's title, renamed in place. */
function Title({ value, onSave }: { value: string; onSave: (title: string) => void }) {
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState(value);
  if (!editing)
    return (
      <h1 className="title-row">
        {value}{" "}
        <button className="link small" onClick={() => setEditing(true)}>
          Rename
        </button>
      </h1>
    );
  return (
    <form
      className="row-wrap"
      onSubmit={(e) => {
        e.preventDefault();
        const t = text.trim();
        if (t && t !== value) onSave(t);
        setEditing(false);
      }}
    >
      <input
        aria-label="Thread title"
        value={text}
        maxLength={200}
        autoFocus
        onChange={(e) => setText(e.target.value)}
      />
      <button type="submit" className="btn pri" disabled={!text.trim()}>
        Save
      </button>
      <button
        type="button"
        className="link"
        onClick={() => {
          setText(value);
          setEditing(false);
        }}
      >
        Cancel
      </button>
    </form>
  );
}

/** Michael's own notes on the matter. Search and the chat read them too. */
function Notes({ value, onSave }: { value: string; onSave: (notes: string) => void }) {
  const [text, setText] = useState(value);
  const changed = text !== value;
  return (
    <section className="card" aria-labelledby="h-notes">
      <h2 id="h-notes">Notes</h2>
      <textarea
        aria-label="Notes"
        rows={3}
        placeholder="What this matter is about, what was agreed on the phone…"
        value={text}
        maxLength={5000}
        onChange={(e) => setText(e.target.value)}
      />
      {changed && (
        <div className="row-wrap">
          <button className="btn pri" onClick={() => onSave(text)}>
            Save notes
          </button>
          <button className="link" onClick={() => setText(value)}>
            Undo
          </button>
        </div>
      )}
    </section>
  );
}

/** The thread's deadlines: tick one off, or add one that came by phone. */
function ThreadDeadlines({
  threadId,
  deadlines,
  onChange,
  onError,
}: {
  threadId: string;
  deadlines: Deadline[];
  onChange: () => void;
  onError: (message: string) => void;
}) {
  const [title, setTitle] = useState("");
  const [due, setDue] = useState("");
  const call = async (fn: () => Promise<unknown>) => {
    try {
      await fn();
      onChange();
    } catch (e) {
      onError((e as Error).message);
    }
  };
  return (
    <section className="card" aria-labelledby="h-deadlines">
      <h2 id="h-deadlines">Deadlines</h2>
      {deadlines.length === 0 && <p className="muted">None.</p>}
      <ul className="plain">
        {deadlines.map((d) => (
          <li
            key={d.id}
            className={d.status !== "open" ? "done" : daysUntil(d.due) <= 7 ? "due-soon" : ""}
          >
            <strong>{day(d.due)}</strong> {d.title}{" "}
            {d.status === "open" ? (
              <>
                <span className="muted small">({dueLabel(d.due)})</span>{" "}
                <button
                  className="link small"
                  aria-label={`Mark done: ${d.title}`}
                  onClick={() =>
                    call(() => api.patch(`/api/deadlines/${d.id}`, { status: "done" }))
                  }
                >
                  Done
                </button>
              </>
            ) : (
              <span className="muted small">({d.status})</span>
            )}
          </li>
        ))}
      </ul>
      <form
        className="row-wrap"
        onSubmit={(e) => {
          e.preventDefault();
          call(async () => {
            await api.post("/api/deadlines", { title: title.trim(), due, thread_id: threadId });
            setTitle("");
            setDue("");
          });
        }}
      >
        <input
          aria-label="New deadline"
          placeholder="Add a deadline"
          value={title}
          maxLength={200}
          onChange={(e) => setTitle(e.target.value)}
        />
        <input
          type="date"
          aria-label="Due on"
          value={due}
          onChange={(e) => setDue(e.target.value)}
        />
        <button
          type="submit"
          className="btn"
          aria-label="Add deadline"
          disabled={!title.trim() || !due}
        >
          Add
        </button>
      </form>
    </section>
  );
}
