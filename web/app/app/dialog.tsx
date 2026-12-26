import {
  useEffect,
  useId,
  useRef,
  useState,
  type ReactNode,
  type FormEvent,
} from "react";
import { Trash2, Pencil } from "lucide-react";
import { api } from "../client";

type Action = "Delete account" | "Delete chat" | "Rename chat";

export function ConfirmDialog({
  action,
  children,
  cancel,
  save,
  initial = "",
}: Readonly<{
  action: Action;
  children: ReactNode;
  cancel: () => void;
  save: (input: string) => Promise<void>;
  initial?: string;
}>) {
  const dialog = useRef<HTMLDialogElement>(null);
  const heading = useId();
  const description = useId();
  const [input, setInput] = useState(initial);
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);
  const rename = action === "Rename chat";
  const account = action === "Delete account";
  const valid = (!account || input === "DELETE") && (!rename || !!input.trim());
  useEffect(() => {
    const element = dialog.current;
    element?.showModal();
    element?.querySelector("input")?.select();
    return () => element?.close();
  }, []);
  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!valid || pending) return;
    setPending(true);
    try {
      await save(rename ? input.trim() : input);
      cancel();
    } catch (e) {
      setPending(false);
      setError((e as Error).message);
    }
  }
  return (
    <dialog
      className="confirm"
      ref={dialog}
      aria-labelledby={heading}
      aria-describedby={description}
      onCancel={(event) => {
        event.preventDefault();
        if (!pending) cancel();
      }}
    >
      <form onSubmit={submit}>
        <h2 id={heading}>
          {rename ? <Pencil size={20} /> : <Trash2 size={20} />}
          {action}
        </h2>
        <p id={description}>{children}</p>
        {(rename || account) && (
          <label>
            {rename ? (
              "Chat name"
            ) : (
              <>
                Type <strong>DELETE</strong> to confirm
              </>
            )}
            <input
              value={input}
              maxLength={rename ? 100 : 64}
              required
              autoComplete="off"
              spellCheck={false}
              onChange={(e) => setInput(e.target.value)}
            />
          </label>
        )}
        {error && <span role="alert">{error}</span>}
        <div className="actions">
          <button
            className="btn outline"
            type="button"
            disabled={pending}
            onClick={cancel}
          >
            Cancel
          </button>
          <button
            className={rename ? "btn" : "btn destructive"}
            type="submit"
            disabled={!valid || pending}
          >
            {pending ? "Saving…" : action}
          </button>
        </div>
      </form>
    </dialog>
  );
}

async function removeAccount(confirmation: string) {
  await api("me/delete", { confirmation });
  window.location.replace("/");
}

export function DeleteAccount() {
  const [open, setOpen] = useState(false);
  return (
    <div className="spread deletion">
      <span>
        Delete account<small>Remove your profile and all saved chats.</small>
      </span>
      <button
        className="btn outline danger"
        type="button"
        onClick={() => setOpen(true)}
      >
        Delete account
      </button>
      {open && (
        <ConfirmDialog
          action="Delete account"
          save={removeAccount}
          cancel={() => setOpen(false)}
        >
          This permanently deletes your account, conversations, preferences and
          saved examples from this workspace. All sessions will end. This cannot
          be undone.
        </ConfirmDialog>
      )}
    </div>
  );
}
