import { useCallback, useEffect, useRef, useState } from "react";
import { api, type Entry } from "../client";

const chat = "Chat";
const route = (id: string) => (id ? "#Chat/" + id : "#Chat");

export function useConversation(refresh: () => void) {
  const [page, setPage] = useState(chat);
  const [entries, setEntries] = useState<Entry[]>([]);
  const [active, setActive] = useState("");
  const [draft, setDraft] = useState("");
  const [pending, setPending] = useState("");
  const [restoring, setRestoring] = useState(false);
  const [error, setError] = useState("");
  const thread = useRef("");
  const request = useRef(0);
  const target = useCallback((node: HTMLDivElement | null) => {
    if (!node) return;
    const frame = requestAnimationFrame(() =>
      node.scrollIntoView({ block: "start" }),
    );
    return () => cancelAnimationFrame(frame);
  }, []);
  const busy = !!pending || restoring;

  function restore(id: string) {
    const version = ++request.current;
    thread.current = crypto.randomUUID();
    setPage(chat);
    setActive(id);
    setDraft("");
    setEntries([]);
    setPending("");
    setError("");
    setRestoring(!!id);
    if (!id) return;
    api<Entry[]>("history/" + id + "/thread")
      .then((rows) => {
        if (version !== request.current) return;
        thread.current = rows[0].thread_id;
        setEntries(rows);
      })
      .catch((e) => {
        if (version === request.current) setError(e.message);
      })
      .finally(() => {
        if (version === request.current) setRestoring(false);
      });
  }

  useEffect(() => {
    thread.current = crypto.randomUUID();
    const sync = () => {
      const hash = location.hash.slice(1);
      if (hash === "Dashboard" || hash === "Settings") {
        setPage(hash);
        return;
      }
      const id = /^Chat\/([\da-f-]{36})$/i.exec(hash)?.[1] ?? "";
      restore(id);
    };
    sync();
    window.addEventListener("popstate", sync);
    return () => {
      window.removeEventListener("popstate", sync);
    };
  }, []);

  function navigate(name: string, id?: string) {
    if (id !== undefined) restore(id);
    setPage(name);
    const hash = name === chat ? route(id ?? active) : "#" + name;
    if (location.hash !== hash) window.history.pushState(null, "", hash);
  }

  async function ask(input: string) {
    const question = input.trim();
    if (question.length < 2 || busy) return;
    const version = ++request.current;
    setPending(question);
    setDraft("");
    setError("");
    try {
      const entry = await api<Entry>("query", {
        question,
        thread_id: thread.current,
      });
      refresh();
      if (version !== request.current) return;
      setEntries((previous) => [...previous, entry]);
      setActive(entry.id);
      if (!["#Settings", "#Dashboard"].includes(location.hash)) {
        window.history.replaceState(null, "", route(entry.id));
      }
    } catch (e) {
      if (version !== request.current) return;
      setError((e as Error).message);
      setDraft(question);
    } finally {
      if (version === request.current) setPending("");
    }
  }

  return {
    page,
    entries,
    active,
    draft,
    setDraft,
    pending,
    restoring,
    busy,
    error,
    setError,
    target,
    navigate,
    ask,
  };
}
