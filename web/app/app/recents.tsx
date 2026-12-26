import { useEffect, useRef, useState } from "react";
import { Ellipsis, Pencil, Pin, PinOff, Trash2 } from "lucide-react";
import { api, type Chat } from "../client";
import { ConfirmDialog } from "./dialog";

type Props = Readonly<{
  chats: Chat[];
  active?: string;
  disabled: boolean;
  open: (entry: string) => void;
  reload: () => void;
  removed: (chat: string) => void;
}>;

export default function Recents({
  chats,
  active,
  disabled,
  open,
  reload,
  removed,
}: Props) {
  const [menu, setMenu] = useState("");
  const [dialog, setDialog] = useState<{
    chat: Chat;
    action: "Rename chat" | "Delete chat";
  }>();
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const panel = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!menu) return;
    function outside(event: PointerEvent) {
      if (!panel.current?.contains(event.target as Node)) setMenu("");
    }
    function escape(event: KeyboardEvent) {
      if (event.key === "Escape") setMenu("");
    }
    document.addEventListener("pointerdown", outside);
    document.addEventListener("keydown", escape);
    return () => {
      document.removeEventListener("pointerdown", outside);
      document.removeEventListener("keydown", escape);
    };
  }, [menu]);

  async function pin(chat: Chat) {
    setSaving(true);
    setError("");
    try {
      await api("chats/" + chat.id, { pinned: !chat.pinned }, "PATCH");
      reload();
      setMenu("");
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setSaving(false);
    }
  }
  async function save(title: string) {
    if (!dialog) return;
    const id = dialog.chat.id;
    if (dialog.action === "Rename chat") {
      await api("chats/" + id, { title }, "PATCH");
    } else {
      await api("chats/" + id + "/delete", {});
      removed(id);
    }
    reload();
  }
  const busy = disabled || saving;
  return (
    <>
      <div className="recent">
        <h4>Recents</h4>
        {error && <span role="alert">{error}</span>}
        {chats.map((chat) => {
          const expanded = menu === chat.id;
          return (
            <div key={chat.id} ref={expanded ? panel : undefined}>
              <div
                className={"chat-row" + (active === chat.id ? " active" : "")}
              >
                <button
                  title={chat.title}
                  disabled={busy}
                  onClick={() => {
                    setMenu("");
                    open(chat.entry_id);
                  }}
                >
                  {chat.pinned && <Pin size={13} aria-label="Pinned" />}
                  <span>{chat.title}</span>
                </button>
                <button
                  aria-label={"Options for " + chat.title}
                  disabled={busy}
                  aria-expanded={expanded}
                  onClick={() => setMenu(expanded ? "" : chat.id)}
                >
                  <Ellipsis size={17} />
                </button>
              </div>
              {expanded && (
                <div className="chat-actions">
                  <button disabled={busy} onClick={() => pin(chat)}>
                    {chat.pinned ? <PinOff size={15} /> : <Pin size={15} />}
                    {chat.pinned ? "Unpin" : "Pin"}
                  </button>
                  <button
                    disabled={busy}
                    onClick={() => {
                      setMenu("");
                      setDialog({ chat, action: "Rename chat" });
                    }}
                  >
                    <Pencil size={15} />
                    Rename
                  </button>
                  <button
                    className="danger"
                    disabled={busy}
                    onClick={() => {
                      setMenu("");
                      setDialog({ chat, action: "Delete chat" });
                    }}
                  >
                    <Trash2 size={15} />
                    Delete
                  </button>
                </div>
              )}
            </div>
          );
        })}
      </div>
      {dialog && (
        <ConfirmDialog
          action={dialog.action}
          initial={
            dialog.action === "Rename chat"
              ? dialog.chat.title.slice(0, 100)
              : ""
          }
          cancel={() => setDialog(undefined)}
          save={save}
        >
          {dialog.action === "Rename chat" ? (
            "Choose a name to display in Recents."
          ) : (
            <>
              Delete “{dialog.chat.title}” and every question and answer in it?
              This cannot be undone.
            </>
          )}
        </ConfirmDialog>
      )}
    </>
  );
}
