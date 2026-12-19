import { api, type Module } from "../api";
import { MODULE_COLOURS, useLoad } from "../util";

export function Modules() {
  const { data, error } = useLoad(() => api.get<Module[]>("/api/modules"), []);
  return (
    <>
      <h1>Modules</h1>
      <p className="muted">
        Installed topic modules and the document types Claude can recognise. Modules are added
        on the server, in <code>modules/</code>.
      </p>
      {error && <p className="error">{error}</p>}
      <div className="stack">
        {data?.map((m) => (
          <section className="card" key={m.id} aria-labelledby={`m-${m.id}`}>
            <h2 id={`m-${m.id}`}>
              <span className="dot" style={{ background: MODULE_COLOURS[m.id] ?? "#62656D" }} />
              {m.name}
            </h2>
            <p className="muted">{m.description}</p>
            <ul className="plain">
              {m.doc_types.map((d) => (
                <li key={d.id}>
                  <strong>{d.name}</strong> <span className="muted">{d.description}</span>
                </li>
              ))}
            </ul>
          </section>
        ))}
      </div>
    </>
  );
}
