import { notFound } from "next/navigation";
import Access from "./screen";
const loginMessages: Record<string, string> = {
  google: "Google sign-in was canceled or expired. Try again.",
  verify: "Sign in with a verified Google email.",
  conflict:
    "This email already has an account. Use your original sign-in method.",
};
export default async function Page({
  params,
  searchParams,
}: Readonly<{
  searchParams: Promise<{ error?: string; reset?: string }>;
  params: Promise<{ access: string }>;
}>) {
  const { access } = await params;
  if (!["signup", "login", "reset", "forgot", "verify"].includes(access))
    notFound();
  const { error, reset } = await searchParams;
  let note = "";
  if (access === "login") {
    if (typeof error === "string" && Object.hasOwn(loginMessages, error))
      note = loginMessages[error];
    if (reset === "done")
      note = "Password updated. Sign in with your new password.";
  }
  return <Access mode={access} initialNote={note} />;
}
