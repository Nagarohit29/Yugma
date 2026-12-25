"use client";
import Link from "next/link";
import { useEffect, useState, type FormEvent } from "react";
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
    "Enter the email you used to sign up.",
    "Send reset link",
  ],
  reset: ["Reset password", "Choose a new password.", "Save password"],
};
export default function Access({ mode }: Readonly<{ mode: string }>) {
  const [options, setOptions] = useState({ google: false, mail: false });
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    api<typeof options>("options")
      .then(setOptions)
      .catch(() => setNote("Service unavailable."));
  }, []);
  const signup = mode === "signup",
    login = mode === "login";
  const [title, description, action] = titles[mode];
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setBusy(true);
    setNote("");
    const form = new FormData(e.currentTarget);
    try {
      await api(mode, {
        ...Object.fromEntries(form),
        ...(signup ? { accepted: form.has("accepted") } : {}),
        ...(mode === "reset" ? { token: location.hash.slice(1) } : {}),
      });
      if (mode === "forgot")
        setNote("If your account exists, check your email for a reset link.");
      else window.location.replace(mode === "reset" ? "/login" : "/app");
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
        {login && (
          <>
            <div className="divider">or</div>
            {options.google ? (
              <button
                type="button"
                className="btn outline"
                onClick={() => window.location.replace("/api/google")}
              >
                Continue with Google
              </button>
            ) : (
              <button
                type="button"
                className="btn outline"
                onClick={() =>
                  setNote(
                    "Google sign-in needs OAuth configuration. Sign in with your email and password.",
                  )
                }
              >
                Continue with Google
              </button>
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
