import { useState } from "react";
import { api, type SearchResult } from "../api";
import { MODULE_COLOURS, useLoad, when } from "../util";

/** The search box in the side bar. Enter opens the results. */
export function SearchBox({ go, initial }: { go: (path: string) => void; initial: string }) {
  const [text, setText] = useState(initial);
  return (
    <form
      role="search"
      className="nav-search"
      onSubmit={(e) => {
        e.preventDefault();
        const q = text.trim();
        if (q) go(`search/${encodeURIComponent(q)}`);
      }}
    >
      <input
        type="search"
        aria-label="Search letters and threads"
        placeholder="Search…"
        value={text}
        onChange={(e) => setText(e.target.value)}
      />
    </form>
  );
}

export function Search({ q, go }: { q: string; go: (path: string) => void }) {
  const found = useLoad(() => api.get<SearchResult>(`/api/search?q=${encodeURIComponent(q)}`), [q]);
  return (
    <>
      <div className="page-head">
        <div>
          <h1>Search</h1>
          <p className="muted">
            Letters and threads with “{q}” in the title, sender, summary or a reference.
          </p>
        </div>
      </div>
      {found.error && <p className="error">{found.error}</p>}
      {found.data && (
        <div className="stack">
          {found.data.letters.length === 0 && found.data.threads.length === 0 && (
            <p className="muted">Nothing found.</p>
          )}
          {found.data.threads.length > 0 && (
            <section className="card" aria-labelledby="h-found-threads">
              <h2 id="h-found-threads">Threads</h2>
              <ul className="plain">
                {found.data.threads.map((t) => (
                  <li key={t.id}>
                    <button className="link" onClick={() => go(`threads/${t.id}`)}>
                      {t.title}
                    </button>{" "}
                    <span className="muted small">
                      {t.module && (
                        <span
                          className="dot"
                          style={{ background: MODULE_COLOURS[t.module] ?? "#62656D" }}
                        />
                      )}
                      {[t.module, t.status].filter(Boolean).join(" · ")}
                    </span>
                  </li>
                ))}
              </ul>
            </section>
          )}
          {found.data.letters.length > 0 && (
            <section className="card" aria-labelledby="h-found-letters">
              <h2 id="h-found-letters">Letters</h2>
              <ul className="plain">
                {found.data.letters.map((l) => (
                  <li key={l.item_id} className="hit">
                    <button
                      className="link strong"
                      onClick={() =>
                        go(l.thread_id ? `threads/${l.thread_id}` : `inbox/${l.item_id}`)
                      }
                    >
                      {l.title}
                    </button>
                    <div className="muted small">
                      {[l.sender, when(l.received_at), l.thread_title ?? "In the Inbox"]
                        .filter(Boolean)
                        .join(" · ")}
                    </div>
                    {l.summary && <p className="small">{l.summary}</p>}
                  </li>
                ))}
              </ul>
            </section>
          )}
          {found.data.more && (
            <p className="muted small">Showing the first 25 of each. Search for more words.</p>
          )}
        </div>
      )}
    </>
  );
}
