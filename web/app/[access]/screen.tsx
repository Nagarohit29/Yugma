"use client";
import Link from "next/link";
import { useEffect, useState, useRef, type FormEvent } from "react";
import { api, languages } from "../client";
import { Brand } from "../brand";
const titles: Record<string, string[]> = {
  signup: [
    "Create your account",
    "Verified answers, from day one.",
    "Create account",
  ],
  login: ["Welcome back", "Log in to ask your data a question.", "Log in"],
  forgot: [
    "Forgot password?",
    "Enter the email you used to create your Yugma password.",
    "Send reset link",
  ],
  reset: ["Reset password", "Choose a new password.", "Save password"],
};
export default function Access({
  mode,
  initialNote,
}: Readonly<{ mode: string; initialNote: string }>) {
  const [options, setOptions] = useState({ google: false, mail: false });
  const [note, setNote] = useState(initialNote);
  const [busy, setBusy] = useState(false);
  const resetToken = useRef("");
  useEffect(() => {
    if (mode === "reset" && location.hash) {
      resetToken.current = location.hash.slice(1);
      window.history.replaceState(null, "", location.pathname);
    }
    api<typeof options>("options")
      .then(setOptions)
      .catch(() => setNote("Service unavailable."));
  }, [mode]);
  const signup = mode === "signup",
    login = mode === "login";
  const [title, description, action] = titles[mode];
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (busy || (mode === "forgot" && !options.mail)) return;
    setBusy(true);
    setNote("");
    const form = new FormData(e.currentTarget);
    try {
      if (mode === "reset") {
        if (!resetToken.current)
          throw new Error(
            "Open the link from your reset email, or request a new link.",
          );
        if (form.get("confirm") !== form.get("password"))
          throw new Error("The passwords do not match.");
        form.delete("confirm");
      }
      await api(mode, {
        ...Object.fromEntries(form),
        ...(signup ? { accepted: form.has("accepted") } : {}),
        ...(mode === "reset" ? { token: resetToken.current } : {}),
      });
      if (mode === "forgot")
        setNote(
          "If this address has a password account, check your inbox for a link. It expires in 15 minutes.",
        );
      else
        window.location.replace(
          mode === "reset" ? "/login?reset=done" : "/app",
        );
    } catch (err) {
      setNote((err as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <main className="auth">
      <Brand />
      <form className={"access " + mode} onSubmit={submit}>
        <header>
          <h1>{title}</h1>
          <p>{description}</p>
        </header>
        <div className="fields">
          {signup && (
            <div className="pair">
              <label>
                <span>First name</span>
                <input
                  required
                  maxLength={60}
                  autoComplete="given-name"
                  name="first_name"
                  placeholder="First name"
                />
              </label>
              <label>
                <span>Last name</span>
                <input
                  required
                  maxLength={60}
                  autoComplete="family-name"
                  name="last_name"
                  placeholder="Last name"
                />
              </label>
            </div>
          )}
          {mode !== "reset" && (
            <label>
              {signup ? "Work email" : "Email"}
              <input
                required
                name="email"
                type="email"
                placeholder="you@company.com"
                autoComplete="email"
              />
            </label>
          )}
          {mode !== "forgot" && (
            <label>
              <span className="spread">
                Password{login && <Link href="/forgot">Forgot?</Link>}
              </span>
              <input
                required
                type="password"
                name="password"
                minLength={8}
                maxLength={128}
                autoComplete={login ? "current-password" : "new-password"}
                placeholder={login ? "••••••••" : "At least 8 characters"}
              />
            </label>
          )}
          {mode === "reset" && (
            <label>
              <span>Confirm password</span>
              <input
                type="password"
                name="confirm"
                autoComplete="new-password"
                required
                minLength={8}
                maxLength={128}
              />
            </label>
          )}
          {signup && (
            <label>
              <span>Preferred language</span>
              <select name="language">
                {languages.map((l) => (
                  <option key={l} value={l}>
                    {l === "Match" ? "Match my input (default)" : l}
                  </option>
                ))}
              </select>
            </label>
          )}
        </div>
        {signup && (
          <label className="agree">
            <input required type="checkbox" name="accepted" />
            <span>
              I agree to the{" "}
              <Link href="/privacy#terms" target="_blank">
                Terms
              </Link>{" "}
              and{" "}
              <Link href="/privacy#privacy" target="_blank">
                Privacy Policy
              </Link>
            </span>
          </label>
        )}
        {mode === "reset" && <Link href="/forgot">Request a new link</Link>}
        {mode === "forgot" && (
          <p>
            Signed up with Google? <Link href="/login">Return to login</Link>{" "}
            and choose Continue with Google.
          </p>
        )}
        {note && <output className="note">{note}</output>}
        {mode === "forgot" && !options.mail ? (
          <p>
            Email recovery requires an SMTP connection. Signed-in users can
            change their password in Settings.
          </p>
        ) : (
          <button
            type="submit"
            disabled={busy}
            className={signup ? "btn orange" : "btn"}
          >
            {busy ? "Please wait…" : action}
          </button>
        )}
        {(login || (signup && options.google)) && (
          <>
            <div className="divider">or</div>
            <button
              type="button"
              className="btn outline google-signin"
              disabled={!options.google}
              onClick={(e) => {
                const terms =
                  e.currentTarget.form?.querySelector<HTMLInputElement>(
                    "input[name=accepted]",
                  );
                if (terms && !terms.reportValidity()) return;
                window.location.replace("/api/google");
              }}
            >
              Continue with Google
            </button>
            {!options.google && (
              <small>Google sign-in is unavailable on this installation.</small>
            )}
          </>
        )}
        <p>
          {login && "New to Yugma? "}
          {signup && "Already have an account? "}
          <Link href={login ? "/signup" : "/login"}>
            {login ? "Sign up" : "Log in"}
          </Link>
        </p>
      </form>
      <Link className="back" href="/">
        ← Back to home
      </Link>
    </main>
  );
}
