import { useEffect, useRef, useState } from "react";
import { api, type ChatMessage } from "../api";
import { useLoad, when } from "../util";

/** Ask Claude about this thread. Claude looks things up in the app and answers;
 * it cannot change or send anything. */
export function ChatPanel({ threadId }: { threadId: string }) {
  const chat = useLoad(() => api.get<ChatMessage[]>(`/api/threads/${threadId}/chat`), [threadId]);
  const [text, setText] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const end = useRef<HTMLDivElement>(null);

  const waiting = chat.data?.some((m) => m.status === "pending") ?? false;
  const { reload } = chat;
  useEffect(() => {
    if (!waiting) return;
    const t = setInterval(reload, 2000);
    return () => clearInterval(t);
  }, [waiting, reload]);
  const count = chat.data?.length ?? 0;
  useEffect(() => {
    end.current?.scrollIntoView?.({ block: "nearest" });
  }, [count]);

  const send = async () => {
    if (!text.trim()) return;
    setBusy(true);
    setError(null);
    try {
      await api.post(`/api/threads/${threadId}/chat`, { text });
      setText("");
      await reload();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="card chat" aria-labelledby="h-chat">
      <h2 id="h-chat">Ask Claude</h2>
      <div className="chat-log" role="log" aria-live="polite">
        {count === 0 && (
          <p className="muted small">
            Questions about this matter: when something is due, what a letter said, which reference
            to quote. Claude looks it up; it cannot change anything.
          </p>
        )}
        {chat.data?.map((m) => (
          <div key={m.id} className={`msg ${m.role}`}>
            <p className="pre">{m.text}</p>
            <span className="muted small">
              {m.role === "assistant" ? "Claude" : "You"} · {when(m.created_at)}
              {m.status === "pending" && " · Claude is looking…"}
              {m.status === "failed" && <span className="error"> · no answer: {m.error}</span>}
            </span>
          </div>
        ))}
        <div ref={end} />
      </div>
      {error && <p className="error">{error}</p>}
      <form
        className="chat-form"
        onSubmit={(e) => {
          e.preventDefault();
          send();
        }}
      >
        <label className="visually-hidden" htmlFor={`chat-${threadId}`}>
          Your question
        </label>
        <textarea
          id={`chat-${threadId}`}
          rows={2}
          value={text}
          placeholder="Ask about this thread"
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              send();
            }
          }}
        />
        <button className="btn pri" type="submit" disabled={busy || !text.trim()}>
          Ask
        </button>
      </form>
    </section>
  );
}
