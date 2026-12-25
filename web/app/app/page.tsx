"use client";
import { useEffect, useRef, useState, type FormEvent } from "react";
import {
  ArrowRight,
  Settings as Gear,
  Menu,
  Moon,
  Paperclip,
  Sun,
  X,
} from "lucide-react";
import { Brand } from "../brand";
import { api, type User, type Overview, type Entry } from "../client";
import Answer from "./answer";
import Settings, { Avatar } from "./settings";

function Dashboard({
  data,
  open,
}: Readonly<{
  data: Overview;
  open: (id: string) => void;
}>) {
  const s = data.stats;
  const cards = [
    [
      "Dual-Path Agreement Rate",
      s.agreement === null ? "—" : (s.agreement * 100).toFixed(1) + "%",
    ],
    ["Queries this week", s.week],
    [
      "Avg. response time",
      s.latency === null ? "—" : (s.latency / 1000).toFixed(1) + "s",
    ],
    ["Flagged / unresolved", s.flagged],
  ];
  return (
    <main className="dashboard">
      <div className="spread">
        <h1>Dashboard</h1>
        <small>Olist e-commerce dataset</small>
      </div>
      <div className="stats">
        {cards.map(([title, value]) => (
          <section key={title}>
            <span>{title}</span>
            <h2>{value}</h2>
          </section>
        ))}
      </div>
      <div className="ledger">
        <table>
          <thead>
            <tr>
              {["Question", "Language", "Status", "Date"].map((t) => (
                <th key={t}>{t}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {data.history.map((h) => (
              <tr key={h.id}>
                <td>
                  <button onClick={() => open(h.id)}>{h.question}</button>
                </td>
                <td>{h.language}</td>
                <td>
                  <span className={"pill " + h.status}>{h.status}</span>
                  {h.flagged ? " ⚑" : ""}
                </td>
                <td>
                  {new Date(h.created_at).toLocaleString(undefined, {
                    month: "short",
                    day: "numeric",
                    hour: "numeric",
                    minute: "2-digit",
                  })}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {!data.history.length && <p>Your questions will appear here.</p>}
      </div>
    </main>
  );
}

export default function Workspace() {
  const [user, setUser] = useState<User>();
  const [data, setData] = useState<Overview>();
  const [page, setPage] = useState("Chat");
  const [menu, setMenu] = useState(false);
  const [entries, setEntries] = useState<Entry[]>([]);
  const [draft, setDraft] = useState("");
  const [pending, setPending] = useState("");
  const [error, setError] = useState("");
  const [dark, setDark] = useState(false);
  const thread = useRef("");
  const upload = useRef<HTMLInputElement>(null);
  const bottom = useRef<HTMLDivElement>(null);
  function load() {
    api<Overview>("history")
      .then(setData)
      .catch((e) => setError(e.message));
  }
  useEffect(() => {
    api<User>("me")
      .then(setUser)
      .catch((e) => setError(e.message));
    load();
    thread.current = crypto.randomUUID();
    const sync = () =>
      setPage(
        ["Dashboard", "Settings"].includes(location.hash.slice(1))
          ? location.hash.slice(1)
          : "Chat",
      );
    const media = matchMedia("(prefers-color-scheme:dark)");
    const appearance = () => setDark(media.matches);
    sync();
    appearance();
    window.addEventListener("popstate", sync);
    media.addEventListener("change", appearance);
    return () => {
      window.removeEventListener("popstate", sync);
      media.removeEventListener("change", appearance);
    };
  }, []);
  useEffect(() => {
    bottom.current?.previousElementSibling?.scrollIntoView({ block: "start" });
  }, [entries, pending, page]);
  if (!user || !data)
    return (
      <main className="auth">
        <Brand />
        <output>{error || "Opening your workspace…"}</output>
      </main>
    );
  const night =
    user.theme === "Dark" || (user.theme === "System default" && dark);
  const change = async (patch: Partial<User>) => {
    const u = await api<User>("me", { ...user, ...patch }, "PATCH");
    setUser(u);
  };
  function go(name: string) {
    setPage(name);
    window.history.pushState(null, "", "#" + name);
    setMenu(false);
    setError("");
  }
  function fresh() {
    go("Chat");
    thread.current = crypto.randomUUID();
    setEntries([]);
    setDraft("");
  }
  async function open(id: string) {
    go("Chat");
    setDraft("");
    try {
      const entry = await api<Entry>("history/" + id);
      thread.current = entry.thread_id;
      setEntries([entry]);
    } catch (e) {
      setError((e as Error).message);
    }
  }
  async function ask(question: string) {
    if (!question.trim() || pending) return;
    setPending(question);
    setDraft("");
    setError("");
    try {
      const entry = await api<Entry>("query", {
        question,
        thread_id: thread.current,
      });
      setEntries((previous) => [...previous, entry]);
      load();
    } catch (e) {
      setError((e as Error).message);
      setDraft(question);
    } finally {
      setPending("");
    }
  }
  async function attach(file?: File) {
    if (!file) return;
    if (file.size > 2048 || !file.name.endsWith(".txt")) {
      setError(
        "Choose a text file containing a question of up to 500 characters.",
      );
      return;
    }
    const text = (await file.text()).trim();
    if (text.length > 500) {
      setError("Question exceeds 500 characters.");
      return;
    }
    setDraft(text);
    setError("");
  }
  const last = entries.at(-1)?.id;
  return (
    <div className={"workspace " + (night ? "dark" : "")}>
      <div className="mobile">
        <button aria-label="Open menu" onClick={() => setMenu(true)}>
          <Menu />
        </button>
        <Brand />
      </div>
      {menu && (
        <button
          className="scrim"
          aria-label="Close menu"
          onClick={() => setMenu(false)}
        />
      )}
      <aside className={menu ? "visible" : ""}>
        <div className="spread">
          <Brand />
          <button
            aria-label="Close"
            className="close"
            onClick={() => setMenu(false)}
          >
            <X />
          </button>
        </div>
        <button className="btn" disabled={!!pending} onClick={fresh}>
          + New query
        </button>
        <div className="links">
          {["Chat", "Dashboard"].map((name) => (
            <button
              key={name}
              className={page === name ? "active" : ""}
              onClick={() => go(name)}
            >
              {name}
            </button>
          ))}
        </div>
        {!!data.history.length && (
          <div className="recent">
            <h4>Recent</h4>
            {data.history.slice(0, 7).map((h) => (
              <button
                disabled={!!pending}
                title={h.question}
                key={h.id}
                className={page === "Chat" && last === h.id ? "active" : ""}
                onClick={() => open(h.id)}
              >
                {h.question}
              </button>
            ))}
          </div>
        )}
        <div className="account">
          <button
            className={page === "Settings" ? "active" : ""}
            onClick={() => go("Settings")}
          >
            <Gear size={16} /> Settings
          </button>
          <button onClick={() => go("Settings")}>
            <Avatar user={user} />
            <span>
              <b>{user.first_name}</b>
              <small>View profile</small>
            </span>
          </button>
        </div>
      </aside>
      {page === "Settings" && <Settings user={user} save={change} />}
      {page === "Dashboard" && <Dashboard data={data} open={open} />}
      {page === "Chat" && (
        <main className="chat">
          <header className="spread">
            <b>Olist e-commerce dataset</b>
            <div>
              <small>
                {user.language === "Match" ? "Match input" : user.language}
              </small>
              <button
                aria-label="Toggle dark mode"
                onClick={() =>
                  change({ theme: night ? "Light" : "Dark" }).catch((e) =>
                    setError(e.message),
                  )
                }
              >
                {night ? <Sun size={16} /> : <Moon size={16} />}
              </button>
            </div>
          </header>
          <div className="scroll">
            <div className="conversation">
              {!entries.length && !pending && (
                <section className="intro">
                  <h1>What would you like to know?</h1>
                  <p>
                    {data.frontier
                      ? "Ask about the 2016–2018 Olist snapshot."
                      : "Local mode · Try a supported question about the 2016–2018 Olist snapshot."}
                  </p>
                  <div>
                    {data.starters.map((q) => (
                      <button
                        key={q}
                        className="btn outline"
                        onClick={() => ask(q)}
                      >
                        {q}
                      </button>
                    ))}
                  </div>
                </section>
              )}
              {entries.map((entry) => (
                <div className="turn" key={entry.id}>
                  <div className="bubble">{entry.question}</div>
                  <Answer entry={entry} show={user.show_code} reload={load} />
                </div>
              ))}
              {pending && (
                <div className="turn">
                  <div className="bubble">{pending}</div>
                  <output>Checking SQL and Pandas…</output>
                </div>
              )}
              {error && <span role="alert">{error}</span>}
              <div ref={bottom} />
            </div>
          </div>
          <form
            className="composer"
            onSubmit={(e: FormEvent) => {
              e.preventDefault();
              void ask(draft);
            }}
          >
            <div>
              <input
                hidden
                type="file"
                accept=".txt"
                ref={upload}
                onChange={(e) => {
                  attach(e.target.files?.[0]).catch(() =>
                    setError("Cannot read this file."),
                  );
                  e.target.value = "";
                }}
              />
              <button
                type="button"
                aria-label="Attach a question from a text file"
                title="Attach question (.txt)"
                onClick={() => upload.current?.click()}
              >
                <Paperclip size={18} />
              </button>
              <input
                type="text"
                required
                minLength={2}
                maxLength={500}
                aria-label="Question"
                placeholder="Ask a question about your business data…"
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
              />
              <button
                className="btn"
                type="submit"
                aria-label="Send question"
                disabled={!!pending}
              >
                <ArrowRight size={19} />
              </button>
            </div>
          </form>
        </main>
      )}
    </div>
  );
}
