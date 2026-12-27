"use client";
import Link from "next/link";
import { useEffect, useState, useRef, type FormEvent } from "react";
import { api, languages } from "../client";
import { Brand } from "../brand";
const titles: Record<string, string[]> = {
  signup: [
    "Create your account",
    "Use an @example.org address for this local demo.",
    "Create account",
  ],
  verify: [
    "Finish signing up",
    "Enter the email that received this link and choose your password.",
    "Create account",
  ],
  login: ["Welcome back", "Log in to ask your data a question.", "Log in"],
  forgot: [
    "Forgot password?",
    "Enter the email you used to create your Yugma password.",
    "Send reset link",
  ],
  reset: [
    "Reset password",
    "Choose a password different from your current and last three passwords.",
    "Save password",
  ],
};
function AccessActions({
  mode,
  google,
  label,
  busy,
  unavailable,
}: Readonly<{
  mode: string;
  google: boolean;
  label: string;
  busy: boolean;
  unavailable: boolean;
}>) {
  const signup = mode === "signup" || mode === "verify";
  return (
    <>
      {unavailable ? (
        <p>
          {signup
            ? "Email signup requires a mail connection."
            : "Email recovery requires a mail connection. Signed-in users can change their password in Settings."}
        </p>
      ) : (
        <button
          type="submit"
          disabled={busy}
          className={signup ? "btn orange" : "btn"}
        >
          {busy ? "Please wait…" : label}
        </button>
      )}
      {(mode === "login" || (mode === "signup" && google)) && (
        <>
          <div className="divider">or</div>
          <button
            type="button"
            className="btn outline google-signin"
            disabled={!google}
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
          {!google && (
            <small>Google sign-in is unavailable on this installation.</small>
          )}
        </>
      )}
    </>
  );
}

export default function Access({
  mode,
  initialNote,
}: Readonly<{ mode: string; initialNote: string }>) {
  const [options, setOptions] = useState({
    google: false,
    mail: false,
    sample_signup: false,
  });
  const [note, setNote] = useState(initialNote);
  const [busy, setBusy] = useState(false);
  const linkToken = useRef("");
  useEffect(() => {
    if ((mode === "reset" || mode === "verify") && location.hash) {
      linkToken.current = location.hash.slice(1);
      window.history.replaceState(null, "", location.pathname);
    }
    api<typeof options>("options")
      .then(setOptions)
      .catch(() => setNote("Service unavailable."));
  }, [mode]);
  const verify = mode === "verify",
    signup = mode === "signup" || verify,
    requestLink = mode === "signup" && !options.sample_signup,
    unavailable = (requestLink || mode === "forgot") && !options.mail,
    login = mode === "login";
  const [title, description, action] = titles[mode];
  const submitLabel = requestLink ? "Send verification link" : action;
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (busy || unavailable) return;
    setBusy(true);
    setNote("");
    const form = new FormData(e.currentTarget);
    try {
      if (requestLink) {
        await api("signup/request", { email: form.get("email") });
        setNote(
          "If this address is available, check your inbox to finish signing up within 15 minutes. Already registered? Log in instead.",
        );
        return;
      }
      if ((mode === "reset" || verify) && !linkToken.current)
        throw new Error(
          "Open the link from your email, or request a new link.",
        );
      if (mode === "reset") {
        if (form.get("confirm") !== form.get("password"))
          throw new Error("The passwords do not match.");
        form.delete("confirm");
      }
      await api(verify ? "signup" : mode, {
        ...Object.fromEntries(form),
        ...(signup ? { accepted: form.has("accepted") } : {}),
        ...(mode === "reset" || verify ? { token: linkToken.current } : {}),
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
          <p>
            {requestLink
              ? "Verify your email first, then choose a password."
              : description}
          </p>
        </header>
        <div className="fields">
          {signup && !requestLink && (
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
          {mode !== "forgot" && !requestLink && (
            <label>
              <span className="spread">
                Password{login && <Link href="/forgot">Forgot?</Link>}
              </span>
              <input
                required
                type="password"
                name="password"
                minLength={login ? 6 : 8}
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
          {signup && !requestLink && (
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
        {verify && <Link href="/signup">Request a new signup link</Link>}
        {mode === "reset" && <Link href="/forgot">Request a new link</Link>}
        {mode === "forgot" && (
          <p>
            Signed up with Google? <Link href="/login">Return to login</Link>{" "}
            and choose Continue with Google.
          </p>
        )}
        {note && <output className="note">{note}</output>}
        <AccessActions
          mode={mode}
          google={options.google}
          label={submitLabel}
          busy={busy}
          unavailable={unavailable}
        />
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
