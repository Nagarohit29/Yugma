"use client";
import { useState } from "react";
import { Check, TriangleAlert } from "lucide-react";
import { api, type Entry, type Part, type Row } from "../client";

function value(v: number | null, measure: string) {
  if (v === null) return "No data";
  const money = ["price", "revenue", "freight", "payments"].includes(measure);
  return (
    (money ? "R$ " : "") +
    v.toLocaleString("en-US", {
      minimumFractionDigits: money ? 2 : 0,
      maximumFractionDigits: 2,
    }) +
    (measure === "late" ? "%" : "")
  );
}
function Results({ rows, part }: Readonly<{ rows: Row[]; part: Part }>) {
  if (!rows.length) return <span>No rows</span>;
  if (!rows[0].label)
    return (
      <strong className="number">{value(rows[0].value, part.measure)}</strong>
    );
  const max = Math.max(...rows.map((r) => r.value || 0));
  return (
    <figure>
      <figcaption>
        {part.measure} by {part.group}
      </figcaption>
      {rows.map((r, i) => (
        <div key={r.label} className="bar">
          <span title={r.label}>{r.label}</span>
          <div>
            <i
              style={{ width: (max ? (100 * (r.value || 0)) / max : 0) + "%" }}
              className={i === 0 ? "peak" : ""}
            />
          </div>
          <b>{value(r.value, part.measure)}</b>
        </div>
      ))}
    </figure>
  );
}
function Code({ part, show }: Readonly<{ part: Part; show: boolean }>) {
  const [sql, setSql] = useState(true);
  const [open, setOpen] = useState(show);
  if (!open)
    return (
      <button className="link" onClick={() => setOpen(true)}>
        Show generated code
      </button>
    );
  return (
    <div className="code">
      <div>
        <button aria-pressed={sql} onClick={() => setSql(true)}>
          SQL path
        </button>
        <button aria-pressed={!sql} onClick={() => setSql(false)}>
          Pandas path
        </button>
        <button className="hide" onClick={() => setOpen(false)}>
          Hide
        </button>
      </div>
      <pre>
        <code>{sql ? part.sql_code : part.python_code}</code>
      </pre>
    </div>
  );
}
export default function Answer({
  entry,
  show,
  reload,
}: Readonly<{
  entry: Entry;
  show: boolean;
  reload: () => void;
}>) {
  const [flag, setFlag] = useState(entry.flagged);
  const [note, setNote] = useState("");
  const { result: r } = entry;
  async function toggle() {
    try {
      const data = await api<{ flagged: boolean }>(
        "history/" + entry.id + "/flag",
        {},
      );
      setFlag(data.flagged);
      reload();
    } catch {
      setNote("Could not save flag.");
    }
  }
  async function copy() {
    try {
      await navigator.clipboard.writeText(
        [
          entry.question,
          r.status,
          r.explanation,
          ...r.parts.map((p) =>
            JSON.stringify({ SQL: p.sql, Pandas: p.python }),
          ),
        ].join("\n"),
      );
      setNote("Copied");
    } catch {
      setNote("Clipboard unavailable.");
    }
  }
  return (
    <article className="answer">
      {r.status === "Verified" ? (
        <div className="verified">
          <Check size={16} /> Verified — both paths agree
        </div>
      ) : (
        <div className="notice">
          <TriangleAlert size={16} /> {r.status}
        </div>
      )}
      <p>{r.explanation}</p>
      {r.parts.map((part) => (
        <section key={part.question}>
          {r.parts.length > 1 && <b>{part.question}</b>}
          {part.matched ? (
            <Results rows={part.sql} part={part} />
          ) : (
            <div className="compare">
              <div>
                SQL
                <Results rows={part.sql} part={part} />
              </div>
              <div>
                Pandas
                <Results rows={part.python} part={part} />
              </div>
            </div>
          )}
          <Code part={part} show={show} />
        </section>
      ))}
      {r.difference && (
        <p>
          Difference (first minus second) ·{" "}
          {value(r.difference.sql[0].value, r.parts[0].measure)}
        </p>
      )}
      <footer>
        <button aria-pressed={flag} onClick={toggle}>
          {flag ? "Remove flag" : "Flag this answer"}
        </button>
        <button onClick={copy}>Copy</button>
        <output>{note}</output>
      </footer>
    </article>
  );
}
