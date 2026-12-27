"use client";
import { useState, type FormEvent } from "react";
import { LogOut } from "lucide-react";
import { DeleteAccount } from "./dialog";
import { api, languages, type User } from "../client";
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
    const values = Object.fromEntries(new FormData(e.currentTarget));
    if (edit === "profile") return update(values);
    setBusy(true);
    setMessage("");
    try {
      await api("password", values);
      setEdit("");
      setMessage("Password changed. Other sessions were signed out.");
    } catch (err) {
      setMessage((err as Error).message);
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
    <form onSubmit={submit} className="fields">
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
          <label>
            <span>Current password</span>
            <input
              required
              type="password"
              autoComplete="current-password"
              name="current"
            />
          </label>
          <label>
            <span>New password</span>
            <input
              required
              type="password"
              autoComplete="new-password"
              minLength={6}
              placeholder="At least 6 characters"
              maxLength={128}
              name="password"
              aria-describedby="password-rule"
            />
            <small id="password-rule">
              Use 6 to 128 characters. Avoid your current and last three
              passwords.
            </small>
          </label>
        </>
      )}
      <div className="actions">
        <button type="submit" className="btn" disabled={busy}>
          Save changes
        </button>
        <button
          className="btn outline"
          type="button"
          onClick={() => setEdit("")}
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
            <button className="btn outline" onClick={() => setEdit("profile")}>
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
                onClick={() => setEdit("password")}
              >
                Change password
              </button>
            </div>
          ) : (
            <small>Google manages your sign-in and password.</small>
          )}
          {edit === "password" && form}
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
