import { useEffect, useMemo, useRef, useState } from "react";
import {
  api,
  originalUrl,
  type AcceptRequest,
  type DeadlineKind,
  type Entity,
  type ItemStatus,
  type ItemView,
  type Module,
  type ThreadSummary,
  type UploadResult,
} from "../api";
import { MODULE_COLOURS, day, useLoad, when } from "../util";

const TABS: { label: string; statuses: ItemStatus[] }[] = [
  { label: "To check", statuses: ["proposed", "failed"] },
  { label: "Being read", statuses: ["new", "processing"] },
  { label: "Filed", statuses: ["accepted"] },
  { label: "Rejected", statuses: ["rejected"] },
];
const SOURCE_LABEL = { upload: "Upload", folder: "Scan", gmail: "Email" } as const;
const REFERENCE_KINDS = [
  "tax-number",
  "vat-number",
  "payroll-tax-number",
  "kvk-number",
  "assessment-number",
  "case-number",
  "payment-reference",
  "iban",
  "invoice-number",
  "customer-number",
  "other",
];
const DEADLINE_KINDS: DeadlineKind[] = ["payment", "response", "filing", "objection", "other"];

type Ctx = { threads: ThreadSummary[]; entities: Entity[]; modules: Module[] };

export function Inbox({ go, open }: { go: (path: string) => void; open?: string }) {
  const [tab, setTab] = useState(0);
  const [selected, setSelected] = useState<string | null>(null);
  // Opened on one letter (from search): show its tab with it selected.
  useEffect(() => {
    if (!open) return;
    let live = true;
    api
      .get<ItemView>(`/api/items/${open}`)
      .then((v) => {
        if (!live) return;
        const i = TABS.findIndex((t) => t.statuses.includes(v.item.status));
        if (i >= 0) setTab(i);
        setSelected(v.item.id);
      })
      .catch(() => {});
    return () => {
      live = false;
    };
  }, [open]);
  const statuses = TABS[tab].statuses.join(",");
  const items = useLoad(() => api.get<ItemView[]>(`/api/items?status=${statuses}`), [statuses]);
  const reading = useLoad(() => api.get<ItemView[]>("/api/items?status=new,processing"), [], 4000);
  const ctx = useLoad<Ctx>(
    async () => ({
      threads: await api.get<ThreadSummary[]>("/api/threads"),
      entities: await api.get<Entity[]>("/api/entities"),
      modules: await api.get<Module[]>("/api/modules"),
    }),
    [],
  );

  // When reading finishes, refresh the list on screen.
  const readingCount = reading.data?.length ?? 0;
  const prev = useRef(readingCount);
  useEffect(() => {
    if (readingCount !== prev.current) items.reload();
    prev.current = readingCount;
  }, [readingCount, items]);

  const list = items.data ?? [];
  const current = list.find((v) => v.item.id === selected) ?? null;

  const afterDecision = (next: ItemView) => {
    items.reload();
    reading.reload();
    ctx.reload();
    const i = list.findIndex((v) => v.item.id === next.item.id);
    const following = list[i + 1] ?? list[i - 1];
    setSelected(following && following.item.id !== next.item.id ? following.item.id : null);
  };

  return (
    <>
      <header className="page-head">
        <div>
          <h1>Inbox</h1>
          <p className="muted">
            Claude reads what arrives and suggests where it belongs. Nothing is filed until you
            accept it.
          </p>
        </div>
      </header>

      <DropZone
        threads={ctx.data?.threads ?? []}
        onUploaded={() => {
          reading.reload();
          items.reload();
        }}
      />

      <div className="tabs" role="tablist" aria-label="Inbox views">
        {TABS.map((t, i) => (
          <button
            key={t.label}
            role="tab"
            aria-selected={i === tab}
            className={i === tab ? "tab active" : "tab"}
            onClick={() => {
              setTab(i);
              setSelected(null);
            }}
          >
            {t.label}
            {i === 1 && readingCount > 0 && <span className="count">{readingCount}</span>}
          </button>
        ))}
      </div>

      {items.error && <p className="error">{items.error}</p>}
      <div className="split">
        <div className="stack list">
          {items.data && list.length === 0 && <p className="muted">Nothing here.</p>}
          {list.map((v) => (
            <ItemCard
              key={v.item.id}
              view={v}
              ctx={ctx.data}
              selected={v.item.id === selected}
              onSelect={() => setSelected(v.item.id)}
            />
          ))}
        </div>
        {current && ctx.data && (
          <Review
            key={current.item.id + current.item.status}
            view={current}
            ctx={ctx.data}
            onDone={afterDecision}
            go={go}
          />
        )}
      </div>
    </>
  );
}

function DropZone({ threads, onUploaded }: { threads: ThreadSummary[]; onUploaded: () => void }) {
  const [over, setOver] = useState(false);
  const [busy, setBusy] = useState(false);
  const [fileUnder, setFileUnder] = useState("");
  const [result, setResult] = useState<UploadResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const input = useRef<HTMLInputElement>(null);

  const send = async (files: File[]) => {
    if (!files.length) return;
    setBusy(true);
    setError(null);
    setResult(null);
    try {
      setResult(await api.upload(files, fileUnder || undefined));
      onUploaded();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
      if (input.current) input.current.value = "";
    }
  };

  return (
    <section
      className={over ? "drop over" : "drop"}
      aria-labelledby="h-drop"
      onDragOver={(e) => {
        e.preventDefault();
        setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => {
        e.preventDefault();
        setOver(false);
        send(Array.from(e.dataTransfer.files));
      }}
    >
      <svg
        aria-hidden="true"
        width="36"
        height="36"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.6"
        strokeLinecap="round"
        strokeLinejoin="round"
      >
        <path d="M12 15V4" />
        <path d="M7 9l5-5 5 5" />
        <path d="M4 15v3a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-3" />
      </svg>
      <div className="grow">
        <h2 id="h-drop">Drop letters, scans, PDFs or emails here</h2>
        <p className="muted">
          PDF, photos, text and .eml files. Claude reads each one and writes a cover sheet.
        </p>
        {busy && <p role="status">Uploading…</p>}
        {result && (
          <p role="status">
            {result.items.length} added
            {result.duplicates.length > 0 &&
              `, already in the archive: ${result.duplicates.join(", ")}`}
            {result.refused.length > 0 && (
              <span className="error"> Not accepted: {result.refused.join("; ")}</span>
            )}
          </p>
        )}
        {error && <p className="error">{error}</p>}
      </div>
      <div className="row-wrap">
        <label className="muted" htmlFor="file-under">
          File under
        </label>
        <select id="file-under" value={fileUnder} onChange={(e) => setFileUnder(e.target.value)}>
          <option value="">Let Claude decide</option>
          {threads
            .filter((t) => t.thread.status !== "closed")
            .map((t) => (
              <option key={t.thread.id} value={t.thread.id}>
                {t.thread.title}
              </option>
            ))}
        </select>
        <label className="btn pri" htmlFor="files">
          Choose files
        </label>
        <input
          id="files"
          ref={input}
          className="visually-hidden"
          type="file"
          multiple
          accept=".pdf,.png,.jpg,.jpeg,.gif,.webp,.txt,.eml,application/pdf,image/*,text/plain,message/rfc822"
          onChange={(e) => send(Array.from(e.target.files ?? []))}
        />
      </div>
    </section>
  );
}

function confidenceClass(c: number | undefined) {
  if (c === undefined) return "";
  return c >= 0.85 ? "sure" : c >= 0.6 ? "unsure" : "doubt";
}

function ItemCard(props: {
  view: ItemView;
  ctx: Ctx | undefined;
  selected: boolean;
  onSelect: () => void;
}) {
  const { item, cost_usd } = props.view;
  const cs = item.cover_sheet;
  const thread = props.ctx?.threads.find(
    (t) => t.thread.id === (item.thread_id ?? item.proposed_thread_id),
  );
  const entity = props.ctx?.entities.find((e) => e.id === item.proposed_entity_id);
  const module = props.ctx?.modules.find((m) => m.id === item.proposed_module);
  return (
    <article className={props.selected ? "card item selected" : "card item"}>
      <div className="meta muted">
        <span className="chip">{SOURCE_LABEL[item.source]}</span>
        {item.sender ? `${item.sender} · ` : ""}
        {when(item.received_at)}
        {cost_usd > 0 && <span className="cost">${cost_usd.toFixed(3)}</span>}
      </div>
      <h3>
        <button className="link title" onClick={props.onSelect}>
          {item.title}
        </button>
      </h3>
      {item.status === "processing" && <p className="muted">Claude is reading it…</p>}
      {item.status === "new" && (
        <p className="muted">
          Waiting to be read{item.error ? ` (will try again: ${item.error})` : ""}
        </p>
      )}
      {item.status === "failed" && <p className="error">Could not be read: {item.error}</p>}
      {(item.status === "proposed" || item.status === "accepted") && (
        <div className="suggest">
          <span className="muted">{item.status === "accepted" ? "Filed" : "Claude suggests"}</span>
          {module && (
            <span className="chip" style={{ color: MODULE_COLOURS[module.id] }}>
              {module.name}
            </span>
          )}
          {entity && <span className="chip">{entity.name}</span>}
          <span className="strong">
            → {thread ? thread.thread.title : `New thread: ${item.proposed_thread_title ?? ""}`}
          </span>
          {item.status === "proposed" && cs.confidence !== undefined && (
            <span className={confidenceClass(cs.confidence)}>
              {Math.round(cs.confidence * 100)}% sure
            </span>
          )}
        </div>
      )}
    </article>
  );
}

type DeadlineRow = { title: string; due: string; kind: DeadlineKind };
type ReferenceRow = { kind: string; value: string; label: string };

function Review(props: {
  view: ItemView;
  ctx: Ctx;
  onDone: (v: ItemView) => void;
  go: (path: string) => void;
}) {
  const { item, documents, cost_usd } = props.view;
  const cs = item.cover_sheet;
  const { threads, entities, modules } = props.ctx;
  const open = threads.filter(
    (t) => t.thread.status !== "closed" || t.thread.id === item.proposed_thread_id,
  );
  const editable = item.status !== "accepted" && item.status !== "processing";

  const [mode, setMode] = useState<"existing" | "new">(
    item.proposed_thread_id ? "existing" : "new",
  );
  const [threadId, setThreadId] = useState(item.proposed_thread_id ?? open[0]?.thread.id ?? "");
  const [newTitle, setNewTitle] = useState(
    item.proposed_thread_title ?? cs.new_thread_title ?? item.title,
  );
  const [module, setModule] = useState(item.proposed_module ?? "general");
  const [entityId, setEntityId] = useState(item.proposed_entity_id ?? "");
  const [docType, setDocType] = useState(cs.doc_type ?? "");
  // A template whose letters look like this one is chosen for a new thread.
  const [template, setTemplate] = useState(
    () =>
      modules
        .find((m) => m.id === (item.proposed_module ?? "general"))
        ?.thread_templates?.find((t) => cs.doc_type && t.doc_types.includes(cs.doc_type))?.id ?? "",
  );
  const [docDate, setDocDate] = useState(cs.doc_date ?? "");
  const [senderOrg, setSenderOrg] = useState(cs.sender_organisation ?? "");
  const [senderName, setSenderName] = useState(cs.sender_name ?? "");
  const [deadlines, setDeadlines] = useState<DeadlineRow[]>(
    (cs.deadlines ?? []).map((d) => ({ title: d.title, due: d.due, kind: d.kind })),
  );
  const [refs, setRefs] = useState<ReferenceRow[]>(cs.references ?? []);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const moduleTypes = useMemo(
    () => modules.find((m) => m.id === module)?.doc_types ?? [],
    [modules, module],
  );
  const templates = useMemo(
    () => modules.find((m) => m.id === module)?.thread_templates ?? [],
    [modules, module],
  );

  const act = async (fn: () => Promise<ItemView>) => {
    setBusy(true);
    setError(null);
    try {
      props.onDone(await fn());
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const accept = () => {
    const body: AcceptRequest = {
      deadlines: deadlines.filter((d) => d.title.trim() && d.due),
      references: refs.filter((r) => r.value.trim()),
      sender_name: senderName || null,
      sender_organisation: senderOrg || null,
      doc_type: docType || null,
      doc_date: docDate || null,
    };
    if (mode === "existing") body.thread_id = threadId;
    else
      Object.assign(body, {
        new_thread_title: newTitle,
        module,
        entity_id: entityId || null,
        template: template || null,
      });
    return act(() => api.post<ItemView>(`/api/items/${item.id}/accept`, body));
  };

  return (
    <aside className="card review" aria-labelledby="h-review">
      <div className="review-head">
        <h2 id="h-review">{item.title}</h2>
        <span className="muted small">Written by Claude · check before accepting</span>
      </div>
      {cs.summary && <p className="summary">{cs.summary}</p>}
      {cs.action_needed && <p className="action">{cs.action_needed}</p>}
      {(cs.warnings?.length ?? 0) > 0 && (
        <ul className="warnings">
          {cs.warnings!.map((w, i) => (
            <li key={i}>{w}</li>
          ))}
        </ul>
      )}
      {item.status === "failed" && <p className="error">Could not be read: {item.error}</p>}

      <h3>Originals</h3>
      <ul className="plain">
        {documents.map((d) => (
          <li key={d.id}>
            <a href={originalUrl(d.id)} target="_blank" rel="noopener noreferrer">
              {d.filename}
            </a>{" "}
            <a className="muted small" href={originalUrl(d.id, true)}>
              download
            </a>
          </li>
        ))}
      </ul>

      {(cs.amounts?.length ?? 0) > 0 && (
        <>
          <h3>Amounts</h3>
          <ul className="plain">
            {cs.amounts!.map((a, i) => (
              <li key={i}>
                {a.label}:{" "}
                <strong>
                  {a.currency} {a.amount.toLocaleString("nl-NL", { minimumFractionDigits: 2 })}
                </strong>
              </li>
            ))}
          </ul>
        </>
      )}

      <fieldset disabled={!editable || busy}>
        <legend>Thread</legend>
        <div className="row-wrap">
          <label>
            <input
              type="radio"
              checked={mode === "existing"}
              onChange={() => setMode("existing")}
              disabled={!open.length}
            />{" "}
            Existing thread
          </label>
          <label>
            <input type="radio" checked={mode === "new"} onChange={() => setMode("new")} /> New
            thread
          </label>
        </div>
        {mode === "existing" ? (
          <label>
            Thread
            <select value={threadId} onChange={(e) => setThreadId(e.target.value)}>
              {open.map((t) => (
                <option key={t.thread.id} value={t.thread.id}>
                  {t.thread.title}
                </option>
              ))}
            </select>
          </label>
        ) : (
          <div className="grid2">
            <label className="span2">
              Title
              <input value={newTitle} onChange={(e) => setNewTitle(e.target.value)} />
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
                {modules.map((m) => (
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
                {entities.map((e) => (
                  <option key={e.id} value={e.id}>
                    {e.name}
                  </option>
                ))}
              </select>
            </label>
            {templates.length > 0 && (
              <label className="span2">
                Template
                <select value={template} onChange={(e) => setTemplate(e.target.value)}>
                  <option value="">None</option>
                  {templates.map((t) => (
                    <option key={t.id} value={t.id}>
                      {t.name} ({t.checklist.length} steps)
                    </option>
                  ))}
                </select>
              </label>
            )}
          </div>
        )}
      </fieldset>

      <fieldset disabled={!editable || busy}>
        <legend>Document</legend>
        <div className="grid2">
          <label>
            Type
            <select value={docType} onChange={(e) => setDocType(e.target.value)}>
              <option value="">Not set</option>
              {moduleTypes.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.name}
                </option>
              ))}
              {docType && !moduleTypes.some((d) => d.id === docType) && (
                <option value={docType}>{docType}</option>
              )}
            </select>
          </label>
          <label>
            Dated
            <input type="date" value={docDate} onChange={(e) => setDocDate(e.target.value)} />
          </label>
          <label>
            Sender (organisation)
            <input value={senderOrg} onChange={(e) => setSenderOrg(e.target.value)} />
          </label>
          <label>
            Sender (person)
            <input value={senderName} onChange={(e) => setSenderName(e.target.value)} />
          </label>
        </div>
      </fieldset>

      <fieldset disabled={!editable || busy}>
        <legend>
          Deadlines {deadlines.length > 0 && <span className="muted">(go on the calendar)</span>}
        </legend>
        {deadlines.map((d, i) => (
          <div className="line" key={i}>
            <input
              aria-label="What"
              value={d.title}
              onChange={(e) => setDeadlines(upd(deadlines, i, { title: e.target.value }))}
            />
            <input
              aria-label="Due"
              type="date"
              value={d.due}
              onChange={(e) => setDeadlines(upd(deadlines, i, { due: e.target.value }))}
            />
            <select
              aria-label="Kind"
              value={d.kind}
              onChange={(e) =>
                setDeadlines(upd(deadlines, i, { kind: e.target.value as DeadlineKind }))
              }
            >
              {DEADLINE_KINDS.map((k) => (
                <option key={k}>{k}</option>
              ))}
            </select>
            <button
              type="button"
              className="icon"
              aria-label={`Remove deadline ${d.title}`}
              onClick={() => setDeadlines(deadlines.filter((_, j) => j !== i))}
            >
              ×
            </button>
            {cs.deadlines?.[i]?.source_quote && cs.deadlines[i].title === d.title && (
              <q className="muted small quote">{cs.deadlines[i].source_quote}</q>
            )}
          </div>
        ))}
        <button
          type="button"
          className="link"
          onClick={() => setDeadlines([...deadlines, { title: "", due: "", kind: "other" }])}
        >
          + Add deadline
        </button>
      </fieldset>

      <fieldset disabled={!editable || busy}>
        <legend>References</legend>
        {refs.map((r, i) => (
          <div className="line" key={i}>
            <select
              aria-label="Kind"
              value={r.kind}
              onChange={(e) => setRefs(upd(refs, i, { kind: e.target.value }))}
            >
              {REFERENCE_KINDS.map((k) => (
                <option key={k}>{k}</option>
              ))}
            </select>
            <input
              aria-label="Value"
              value={r.value}
              onChange={(e) => setRefs(upd(refs, i, { value: e.target.value }))}
            />
            <input
              aria-label="Meaning"
              value={r.label}
              onChange={(e) => setRefs(upd(refs, i, { label: e.target.value }))}
            />
            <button
              type="button"
              className="icon"
              aria-label={`Remove reference ${r.value}`}
              onClick={() => setRefs(refs.filter((_, j) => j !== i))}
            >
              ×
            </button>
          </div>
        ))}
        <button
          type="button"
          className="link"
          onClick={() => setRefs([...refs, { kind: "case-number", value: "", label: "" }])}
        >
          + Add reference
        </button>
      </fieldset>

      {error && <p className="error">{error}</p>}
      <div className="row-wrap actions">
        {editable && (
          <button
            className="btn pri"
            onClick={accept}
            disabled={busy || (mode === "new" ? !newTitle.trim() : !threadId)}
          >
            Accept and file
          </button>
        )}
        {item.status !== "accepted" && item.status !== "rejected" && (
          <button
            className="btn"
            onClick={() => act(() => api.post<ItemView>(`/api/items/${item.id}/reject`))}
            disabled={busy}
          >
            Reject
          </button>
        )}
        {(item.status === "failed" || item.status === "rejected" || item.status === "proposed") && (
          <button
            className="btn"
            onClick={() => act(() => api.post<ItemView>(`/api/items/${item.id}/retry`))}
            disabled={busy}
          >
            Read again
          </button>
        )}
        {item.status === "accepted" && item.thread_id && (
          <button className="btn" onClick={() => props.go(`threads/${item.thread_id}`)}>
            Open thread
          </button>
        )}
      </div>
      {cs.reader && (
        <p className="muted small">
          Read by {cs.reader.model} ({cs.reader.prompt_version}) on {day(cs.reader.read_at)}
          {cost_usd > 0 && `, cost $${cost_usd.toFixed(3)}`}
          {cs.reader.notes.length > 0 && `. Notes: ${cs.reader.notes.join("; ")}`}
        </p>
      )}
    </aside>
  );
}

function upd<T>(rows: T[], i: number, change: Partial<T>): T[] {
  return rows.map((r, j) => (j === i ? { ...r, ...change } : r));
}
