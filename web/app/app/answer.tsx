"use client";
import { useState } from "react";
import { Check, Copy, Flag, TriangleAlert } from "lucide-react";
import { api, type Entry, type Part } from "../client";
import Results, { resultText, summary, value } from "./results";

type Controls = Readonly<{ ask: (question: string) => void; busy: boolean }>;

function Choices({
  result,
  ask,
  busy,
}: Controls & Readonly<{ result: Entry["result"] }>) {
  const { calendar, choices } = result;
  if (!choices?.length) return null;
  return (
    <div className="choices">
      {calendar && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            const day = new FormData(e.currentTarget).get("day");
            if (typeof day === "string") ask("Top 5 products on " + day);
          }}
        >
          <input
            type="date"
            name="day"
            aria-label="Sales date"
            required
            min={calendar.min}
            max={calendar.max}
            defaultValue="2017-11-24"
          />
          <button className="btn" disabled={busy} type="submit">
            Compare products
          </button>
        </form>
      )}
      {choices.map((q) => (
        <button
          key={q}
          className="btn outline"
          disabled={busy}
          onClick={() => ask(q)}
        >
          {q}
        </button>
      ))}
    </div>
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
  ask,
  busy,
}: Controls &
  Readonly<{
    entry: Entry;
    show: boolean;
    reload: () => void;
  }>) {
  const [flag, setFlag] = useState(entry.flagged);
  const [note, setNote] = useState("");
  const [saving, setSaving] = useState(false);
  const { result: r } = entry;
  async function toggle() {
    setSaving(true);
    setNote("");
    try {
      const data = await api<{ flagged: boolean }>(
        "history/" + entry.id + "/flag",
        {},
      );
      setFlag(data.flagged);
      reload();
    } catch {
      setNote("Could not save flag.");
    } finally {
      setSaving(false);
    }
  }
  async function copy() {
    try {
      await navigator.clipboard.writeText(
        [
          entry.question,
          r.status,
          r.parts.length ? "" : r.explanation,
          ...r.parts.map(resultText),
          r.difference
            ? "Difference · " +
              value(r.difference.sql[0].value, r.parts[0].measure)
            : "",
        ]
          .filter(Boolean)
          .join("\n"),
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
      {(r.status !== "Verified" ||
        r.language !== "English" ||
        r.parts[0]?.period === undefined) && <p>{r.explanation}</p>}
      <Choices result={r} ask={ask} busy={busy} />
      {r.parts.map((part) => (
        <section key={part.question}>
          {part.matched ? <p>{summary(part)}</p> : <b>{part.question}</b>}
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
        <button disabled={saving} aria-pressed={flag} onClick={toggle}>
          <Flag size={14} />
          {flag ? "Remove flag" : "Flag this answer"}
        </button>
        <button onClick={copy}>
          <Copy size={14} /> Copy
        </button>
        <output>{note}</output>
      </footer>
    </article>
  );
}
