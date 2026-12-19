import { useEffect, useState } from "react";
import { api, exportUrl, type Draft, type DraftStatus } from "../api";
import { when } from "../util";

const STATUS: Record<DraftStatus, string> = {
  requested: "Claude is writing",
  draft: "To check",
  approved: "Approved",
  exported: "Exported",
  discarded: "Discarded",
};

/** Drafts in a thread: ask Claude for one, check and edit it, approve, export.
 * The app never sends: an exported file is opened and sent by Michael himself. */
export function DraftsPanel(props: { threadId: string; drafts: Draft[]; onChange: () => void }) {
  const [asking, setAsking] = useState(false);
  const [showOld, setShowOld] = useState(false);
  const live = props.drafts.filter((d) => d.status !== "discarded");
  const discarded = props.drafts.length - live.length;
  const sorted = [...(showOld ? props.drafts : live)].sort((a, b) =>
    b.created_at.localeCompare(a.created_at),
  );

  // While Claude writes, look again every few seconds.
  const writing = props.drafts.some((d) => d.status === "requested");
  const { onChange } = props;
  useEffect(() => {
    if (!writing) return;
    const t = setInterval(onChange, 3000);
    return () => clearInterval(t);
  }, [writing, onChange]);

  return (
    <section className="stack" aria-labelledby="h-drafts">
      <div className="page-head tight">
        <h2 id="h-drafts">Drafts</h2>
        <button className="btn" onClick={() => setAsking(!asking)} aria-expanded={asking}>
          Ask Claude for a draft
        </button>
      </div>
      {asking && (
        <AskForm
          threadId={props.threadId}
          onDone={() => {
            setAsking(false);
            props.onChange();
          }}
        />
      )}
      {sorted.length === 0 && !asking && <p className="muted">No drafts in this thread.</p>}
      {sorted.map((d) => (
        <DraftCard key={d.id} draft={d} onChange={props.onChange} />
      ))}
      {discarded > 0 && (
        <button className="link small" onClick={() => setShowOld(!showOld)}>
          {showOld ? "Hide discarded drafts" : `Show ${discarded} discarded`}
        </button>
      )}
    </section>
  );
}

function AskForm({ threadId, onDone }: { threadId: string; onDone: () => void }) {
  const [instructions, setInstructions] = useState("");
  const [recipient, setRecipient] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  return (
    <form
      className="card stack"
      onSubmit={async (e) => {
        e.preventDefault();
        setBusy(true);
        try {
          await api.post(`/api/threads/${threadId}/drafts`, {
            instructions,
            recipient,
          });
          onDone();
        } catch (err) {
          setError((err as Error).message);
        } finally {
          setBusy(false);
        }
      }}
    >
      <label>
        What should it say?
        <textarea
          rows={3}
          value={instructions}
          onChange={(e) => setInstructions(e.target.value)}
          placeholder="e.g. Object to the assessment pro forma, grounds to follow"
          required
        />
      </label>
      <label>
        For (optional)
        <input
          value={recipient}
          onChange={(e) => setRecipient(e.target.value)}
          placeholder="Belastingdienst, or an email address"
        />
      </label>
      <p className="muted small">
        Claude reads this thread's letters and writes a draft for you to check. Nothing is sent.
      </p>
      {error && <p className="error">{error}</p>}
      <div className="row-wrap">
        <button className="btn pri" type="submit" disabled={busy || !instructions.trim()}>
          Write draft
        </button>
      </div>
    </form>
  );
}

export function DraftCard({ draft, onChange }: { draft: Draft; onChange: () => void }) {
  const [subject, setSubject] = useState(draft.subject);
  const [recipient, setRecipient] = useState(draft.recipient);
  const [body, setBody] = useState(draft.body);
  const [changes, setChanges] = useState("");
  const [redrafting, setRedrafting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // A new version from the server (Claude finished, or a reload) replaces the form.
  useEffect(() => {
    setSubject(draft.subject);
    setRecipient(draft.recipient);
    setBody(draft.body);
  }, [draft.updated_at, draft.subject, draft.recipient, draft.body]);

  const dirty = subject !== draft.subject || recipient !== draft.recipient || body !== draft.body;
  const editable = draft.status === "draft" || draft.status === "approved";

  const run = async (fn: () => Promise<unknown>) => {
    setError(null);
    try {
      await fn();
      onChange();
    } catch (e) {
      setError((e as Error).message);
    }
  };
  const save = () => api.patch(`/api/drafts/${draft.id}`, { subject, recipient, body });

  return (
    <article
      className={`card draft ${draft.status}`}
      aria-label={`Draft: ${draft.subject || draft.instructions}`}
    >
      <div className="meta muted">
        <span className={`chip st-${draft.status}`}>{STATUS[draft.status]}</span>
        {when(draft.updated_at)}
        {draft.model && <span className="small">· {draft.model}</span>}
      </div>
      <p className="small muted">
        Asked: <span className="pre">{draft.instructions}</span>
      </p>

      {draft.status === "requested" && <p className="muted">Claude is writing this draft…</p>}
      {draft.error && (
        <p className="error" role="alert">
          Writing failed: {draft.error}
        </p>
      )}
      {draft.notes && (
        <div className="warnings" role="note">
          <strong>Check before approving</strong>
          <p className="pre">{draft.notes}</p>
        </div>
      )}

      {draft.status !== "requested" &&
        (editable ? (
          <div className="stack">
            <label>
              To
              <input value={recipient} onChange={(e) => setRecipient(e.target.value)} />
            </label>
            <label>
              Subject
              <input value={subject} onChange={(e) => setSubject(e.target.value)} />
            </label>
            <label>
              Text
              <textarea
                rows={Math.min(24, Math.max(8, body.split("\n").length + 1))}
                value={body}
                onChange={(e) => setBody(e.target.value)}
              />
            </label>
            {draft.status === "approved" && dirty && (
              <p className="muted small">Saving a change withdraws the approval.</p>
            )}
          </div>
        ) : (
          (draft.subject || draft.body) && (
            <div className="letter">
              {draft.recipient && <p className="small muted">To: {draft.recipient}</p>}
              <p className="strong">{draft.subject}</p>
              <p className="pre">{draft.body}</p>
            </div>
          )
        ))}

      {redrafting && (
        <form
          className="stack"
          onSubmit={(e) => {
            e.preventDefault();
            run(async () => {
              if (dirty) await save();
              await api.post(`/api/drafts/${draft.id}/redraft`, {
                instructions: changes,
              });
              setRedrafting(false);
              setChanges("");
            });
          }}
        >
          <label>
            What should change?
            <textarea rows={2} value={changes} onChange={(e) => setChanges(e.target.value)} />
          </label>
          <div className="row-wrap">
            <button className="btn pri" type="submit">
              Rewrite
            </button>
            <button className="btn" type="button" onClick={() => setRedrafting(false)}>
              Cancel
            </button>
          </div>
        </form>
      )}

      {error && <p className="error">{error}</p>}

      <div className="row-wrap actions">
        {editable && dirty && (
          <button className="btn" onClick={() => run(save)}>
            Save changes
          </button>
        )}
        {draft.status === "draft" && (
          <button
            className="btn pri"
            disabled={dirty || !draft.body.trim()}
            title={dirty ? "Save your changes first" : undefined}
            onClick={() => run(() => api.post(`/api/drafts/${draft.id}/approve`))}
          >
            Approve
          </button>
        )}
        {(draft.status === "approved" || draft.status === "exported") && !dirty && (
          <>
            <a
              className="btn pri"
              href={exportUrl(draft.id, "eml")}
              download
              onClick={() => setTimeout(onChange, 1000)}
            >
              Export for mail (.eml)
            </a>
            <a
              className="btn"
              href={exportUrl(draft.id, "txt")}
              download
              onClick={() => setTimeout(onChange, 1000)}
            >
              Export as text
            </a>
          </>
        )}
        {(editable || draft.status === "discarded") && !redrafting && (
          <button className="btn" onClick={() => setRedrafting(true)}>
            Ask for changes
          </button>
        )}
        {draft.status !== "exported" && draft.status !== "discarded" && (
          <button
            className="btn"
            onClick={() => run(() => api.post(`/api/drafts/${draft.id}/discard`))}
          >
            Discard
          </button>
        )}
      </div>
      {draft.status === "approved" && (
        <p className="muted small">
          Approved. Export it, then send it yourself from your mail app or on paper.
        </p>
      )}
      {draft.status === "exported" && (
        <p className="muted small">Exported for you to send. The app keeps it as a record.</p>
      )}
    </article>
  );
}
