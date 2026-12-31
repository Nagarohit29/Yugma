"use client";
import { Eye, EyeOff } from "lucide-react";
import { useEffect, useId, useRef, useState, type ReactNode } from "react";

export function PasswordField({
  label,
  name = "password",
  autoComplete = "new-password",
  minLength = autoComplete === "new-password" ? 8 : undefined,
  placeholder,
  action,
  hint,
  error,
}: Readonly<{
  label: string;
  name?: "password" | "current" | "confirm";
  autoComplete?: "current-password" | "new-password";
  minLength?: number;
  placeholder?: string;
  action?: ReactNode;
  hint?: string;
  error?: string;
}>) {
  const id = useId();
  const field = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const [visible, setVisible] = useState(false);
  const Icon = visible ? EyeOff : Eye;
  const toggle = (visible ? "Hide " : "Show ") + label.toLowerCase();

  useEffect(() => {
    const form = input.current?.form;
    const mask = () => setVisible(false);
    form?.addEventListener("submit", mask);
    return () => form?.removeEventListener("submit", mask);
  }, []);

  useEffect(() => {
    if (error) {
      input.current?.focus({ preventScroll: true });
      field.current?.scrollIntoView({ block: "nearest" });
    }
  }, [error]);

  return (
    <div ref={field} className="password-field">
      <div className="spread">
        <label htmlFor={id}>{label}</label>
        {action}
      </div>
      <div className="password-control">
        <input
          ref={input}
          id={id}
          type={visible ? "text" : "password"}
          required
          name={name}
          minLength={minLength}
          maxLength={128}
          autoComplete={autoComplete}
          autoCapitalize="none"
          autoCorrect="off"
          spellCheck={false}
          placeholder={placeholder}
          aria-invalid={error ? true : undefined}
          aria-describedby={error || hint ? id + "-feedback" : undefined}
        />
        <button
          type="button"
          aria-label={toggle}
          aria-controls={id}
          title={toggle}
          onClick={() => setVisible((shown) => !shown)}
        >
          <Icon size={18} aria-hidden="true" />
        </button>
      </div>
      {error ? (
        <span role="alert" id={id + "-feedback"}>
          {error}
        </span>
      ) : (
        hint && <small id={id + "-feedback"}>{hint}</small>
      )}
    </div>
  );
}
