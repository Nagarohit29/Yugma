"use client";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { LogOut } from "lucide-react";
import { DeleteAccount } from "./dialog";
import { api, ApiError, languages, type User } from "../client";
import { PasswordField } from "../password-field";

function usePasswordRetry() {
  const [retry, setRetry] = useState<{ until: number; seconds: number }>();
  const until = retry?.until;
  useEffect(() => {
    if (!until) return;
    const timer = window.setInterval(() => {
      const seconds = Math.ceil((until - Date.now()) / 1000);
      setRetry(seconds > 0 ? { until, seconds } : undefined);
    }, 1000);
    return () => window.clearInterval(timer);
  }, [until]);
  function start(seconds: number) {
    setRetry({ until: Date.now() + seconds * 1000, seconds });
  }
  return { seconds: retry?.seconds ?? 0, start };
}

async function changePassword(form: FormData) {
  const current = form.get("current");
  const password = form.get("password");
  if (typeof current !== "string" || !current)
    throw new ApiError("Enter your current password.", "current");
  if (current === password)
    throw new ApiError(
      "Your new password must be different from your current password.",
      "password",
    );
  if (typeof password !== "string" || [...password].length < 8)
    throw new ApiError(
      "Use at least 8 characters for your new password.",
      "password",
    );
  await api("password", { current, password });
}

export function Avatar({ user }: Readonly<{ user: User }>) {
  return (
    <span className="avatar">
      {(user.first_name[0] + (user.last_name[0] || "")).toUpperCase()}
    </span>
  );
}
export default function Settings({
  user,
  save,
}: Readonly<{
  user: User;
  save: (change: Partial<User>) => Promise<void>;
}>) {
  const [edit, setEdit] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [passwordError, setPasswordError] = useState<ApiError>();
  const [changed, setChanged] = useState(false);
  const retry = usePasswordRetry();
  const waiting = edit === "password" && retry.seconds > 0;
  const submitButton = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (waiting) submitButton.current?.scrollIntoView({ block: "nearest" });
  }, [waiting]);
  function editForm(name: string) {
    setMessage("");
    setChanged(false);
    setPasswordError(undefined);
    setEdit(name);
  }
  async function update(change: Partial<User>) {
    setBusy(true);
    setMessage("");
    try {
      await save(change);
      setMessage("Saved");
      setEdit("");
    } catch (err) {
      setMessage((err as Error).message);
    } finally {
      setBusy(false);
    }
  }
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (busy || waiting) return;
    const values = new FormData(e.currentTarget);
    if (edit === "profile") return update(Object.fromEntries(values));
    setBusy(true);
    setPasswordError(undefined);
    try {
      await changePassword(values);
      setEdit("");
      setChanged(true);
    } catch (err) {
      const error =
        err instanceof ApiError
          ? err
          : new ApiError("Unable to change your password. Please try again.");
      if (Number.isSafeInteger(error.retryAfter) && error.retryAfter > 0)
        retry.start(error.retryAfter);
      else setPasswordError(error);
    } finally {
      setBusy(false);
    }
  }
  const [loggingOut, setLoggingOut] = useState(false);
  async function logout() {
    if (loggingOut || busy) return;
    setLoggingOut(true);
    setMessage("");
    try {
      await api("logout", {});
      window.location.replace("/login");
    } catch {
      setLoggingOut(false);
      setMessage("Please try signing out again.");
    }
  }
  const form = (
    <form
      method="post"
      onSubmit={submit}
      noValidate={edit === "password"}
      onInput={() => setPasswordError(undefined)}
      className="fields"
    >
      {edit === "profile" ? (
        <>
          <label>
            <span>First name</span>
            <input
              required
              name="first_name"
              maxLength={60}
              defaultValue={user.first_name}
            />
          </label>
          <label>
            <span>Last name</span>
            <input
              required={!user.google_account}
              name="last_name"
              maxLength={60}
              defaultValue={user.last_name}
            />
          </label>
        </>
      ) : (
        <>
          <PasswordField
            label="Current password"
            name="current"
            autoComplete="current-password"
            error={
              passwordError?.field === "current"
                ? passwordError.message
                : undefined
            }
          />
          <PasswordField
            label="New password"
            placeholder="At least 8 characters"
            hint="Use 8 to 128 characters. Avoid your current and last three passwords."
            error={
              passwordError?.field === "password"
                ? passwordError.message
                : undefined
            }
          />
          {passwordError && !passwordError.field && (
            <span role="alert">{passwordError.message}</span>
          )}
          {waiting && (
            <span role="alert" id="password-wait">
              Too many attempts. Your password has not changed. Wait for the
              timer to finish, then save again.
            </span>
          )}
        </>
      )}
      <div className="actions">
        <button
          ref={submitButton}
          type="submit"
          className="btn"
          disabled={busy || waiting}
          aria-describedby={waiting ? "password-wait" : undefined}
        >
          {waiting ? `Try again in ${retry.seconds}s` : "Save changes"}
        </button>
        <button
          className="btn outline"
          type="button"
          disabled={busy}
          onClick={() => editForm("")}
        >
          Cancel
        </button>
      </div>
    </form>
  );
  return (
    <main className="settings">
      <div>
        <div className="spread">
          <h1>Settings</h1>
          <output>{message}</output>
        </div>
        <section>
          <h3>Profile</h3>
          <div className="person">
            <Avatar user={user} />
            <div>
              <strong>
                {user.first_name} {user.last_name}
              </strong>
              <small>{user.email}</small>
            </div>
            <button
              className="btn outline"
              disabled={busy}
              onClick={() => editForm("profile")}
            >
              Edit profile
            </button>
          </div>
          {edit === "profile" && form}
        </section>
        <section>
          <h3>Preferences</h3>
          <label className="spread">
            <span>
              Reply language<small>Default: match the language I type in</small>
            </span>
            <select
              disabled={busy}
              value={user.language}
              onChange={(e) => update({ language: e.target.value })}
            >
              {languages.map((language) => (
                <option key={language} value={language}>
                  {language === "Match"
                    ? "Match my input (default)"
                    : "Always " + language}
                </option>
              ))}
            </select>
          </label>
          <label className="spread">
            <span>
              Appearance<small>Light, dark, or match system</small>
            </span>
            <select
              value={user.theme}
              disabled={busy}
              onChange={(e) => update({ theme: e.target.value })}
            >
              {["Light", "Dark", "System default"].map((item) => (
                <option key={item}>{item}</option>
              ))}
            </select>
          </label>
          <div className="spread">
            <span>
              <span>Show generated code by default</span>
              <small>Display SQL / Pandas tabs on every answer</small>
            </span>
            <button
              className="switch"
              role="switch"
              aria-label="Show generated code by default"
              aria-checked={user.show_code}
              disabled={busy}
              onClick={() => update({ show_code: !user.show_code })}
            >
              <span />
            </button>
          </div>
        </section>
        <section className="security">
          <h3>Security</h3>
          {!user.google_account ? (
            <div className="spread">
              <span>Password</span>
              <button
                className="btn outline"
                disabled={busy}
                onClick={() => editForm("password")}
              >
                Change password
              </button>
            </div>
          ) : (
            <small>Google manages your sign-in and password.</small>
          )}
          {edit === "password" && form}
          {changed && (
            <output>Password changed. Other sessions were signed out.</output>
          )}
          <div className="spread">
            <span>
              Current session<small>Sign out on this device.</small>
            </span>
            <button
              type="button"
              className="btn outline logout"
              disabled={busy || loggingOut}
              aria-busy={loggingOut}
              onClick={logout}
            >
              <LogOut size={17} aria-hidden="true" />
              {loggingOut ? "Logging out…" : "Log out"}
            </button>
          </div>
          <DeleteAccount />
        </section>
      </div>
    </main>
  );
}
