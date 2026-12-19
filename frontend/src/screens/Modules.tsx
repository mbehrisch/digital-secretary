import { useEffect, useRef, useState } from "react";
import { api, type CalendarRule, type Entity, type Module } from "../api";
import { MODULE_COLOURS, useLoad } from "../util";

const REPEAT = { monthly: "Monthly", quarterly: "Quarterly", yearly: "Yearly" };

export function Modules() {
  const mods = useLoad(() => api.get<Module[]>("/api/modules"), []);
  const ents = useLoad(() => api.get<Entity[]>("/api/entities"), []);
  return (
    <>
      <h1>Modules</h1>
      <p className="muted">
        Installed topic modules: the documents Claude recognises, recurring deadlines and thread
        templates. Modules are added on the server, in <code>modules/</code>.
      </p>
      {(mods.error || ents.error) && <p className="error">{mods.error || ents.error}</p>}
      <div className="stack">
        {mods.data?.map((m) => (
          <section className="card" key={m.id} aria-labelledby={`m-${m.id}`}>
            <h2 id={`m-${m.id}`}>
              <span className="dot" style={{ background: MODULE_COLOURS[m.id] ?? "#62656D" }} />
              {m.name}
            </h2>
            <p className="muted">{m.description}</p>
            {m.calendar_rules.length > 0 && ents.data && (
              <Rules rules={m.calendar_rules} entities={ents.data} onChange={ents.reload} />
            )}
            {m.thread_templates.length > 0 && (
              <>
                <h3>Thread templates</h3>
                <ul className="plain">
                  {m.thread_templates.map((t) => (
                    <li key={t.id}>
                      <strong>{t.name}</strong>{" "}
                      <span className="muted">
                        {t.checklist.length} steps, chosen when you start a thread
                      </span>
                    </li>
                  ))}
                </ul>
              </>
            )}
            <h3>Document types</h3>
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

/** Which recurring deadlines apply to whom. Switching one on puts the coming
 * deadlines on the calendar right away; switching it off keeps those made. */
function Rules(props: { rules: CalendarRule[]; entities: Entity[]; onChange: () => void }) {
  const [msg, setMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  // The API takes the whole list per company, so two quick clicks build on
  // the list as last sent, not as last loaded.
  const sent = useRef<Record<string, string[]>>({});
  useEffect(() => {
    sent.current = {};
  }, [props.entities]);

  const toggle = async (ent: Entity, ruleId: string, on: boolean) => {
    setError(null);
    setMsg(null);
    const current = sent.current[ent.id] ?? ent.calendar_rules;
    const next = on
      ? [...current.filter((r) => r !== ruleId), ruleId]
      : current.filter((r) => r !== ruleId);
    sent.current[ent.id] = next;
    try {
      const r = await api.put<{ deadlines_made: unknown[] }>(`/api/entities/${ent.id}/rules`, {
        calendar_rules: next,
      });
      const n = r.deadlines_made.length;
      if (on)
        setMsg(
          n
            ? `Added ${n} deadline${n === 1 ? "" : "s"} to the calendar.`
            : "Switched on. Its coming deadlines are on the calendar already.",
        );
      else setMsg("Switched off. Deadlines already on the calendar stay; cancel them there.");
      props.onChange();
    } catch (e) {
      delete sent.current[ent.id];
      setError((e as Error).message);
    }
  };

  return (
    <>
      <h3>Recurring deadlines</h3>
      <table className="table">
        <thead>
          <tr>
            <th scope="col">Deadline</th>
            {props.entities.map((e) => (
              <th scope="col" key={e.id}>
                {e.name}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {props.rules.map((r) => (
            <tr key={r.id}>
              <td>
                <strong>{r.name}</strong>
                <div className="muted small">
                  {REPEAT[r.repeat]}. {r.description}
                </div>
              </td>
              {props.entities.map((e) => (
                <td key={e.id}>
                  {r.for_kinds.includes(e.kind) ? (
                    <input
                      type="checkbox"
                      aria-label={`${r.name} for ${e.name}`}
                      checked={e.calendar_rules.includes(r.id)}
                      onChange={(ev) => toggle(e, r.id, ev.target.checked)}
                    />
                  ) : (
                    <span className="muted small">n/a</span>
                  )}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      {msg && (
        <p className="small" role="status">
          {msg}
        </p>
      )}
      {error && <p className="error">{error}</p>}
    </>
  );
}
