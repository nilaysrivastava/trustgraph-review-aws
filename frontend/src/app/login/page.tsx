"use client";

import { ArrowRight, KeyRound } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { FormEvent, Suspense, useEffect, useState } from "react";

import { DemoButton } from "@/components/demo-button";
import { useAuth } from "@/lib/auth";
import { safeRedirect } from "@/lib/redirect";

type Mode = "signin" | "new-password" | "request-reset" | "confirm-reset";

const copy: Record<Mode, { eyebrow: string; title: string; submit: string }> = {
  signin: { eyebrow: "STAFF", title: "Sign in to the review workspace", submit: "Sign in" },
  "new-password": { eyebrow: "FIRST SIGN-IN", title: "Replace your temporary password", submit: "Save and sign in" },
  "request-reset": { eyebrow: "PASSWORD RECOVERY", title: "Request a reset code", submit: "Send reset code" },
  "confirm-reset": { eyebrow: "PASSWORD RECOVERY", title: "Set a new password", submit: "Update password" },
};

export default function LoginPage() {
  return <Suspense fallback={<main className="auth-layout" aria-busy="true"><span className="sr-only">Loading sign in</span></main>}><LoginContent /></Suspense>;
}

function LoginContent() {
  const auth = useAuth();
  const router = useRouter();
  const search = useSearchParams();
  const [mode, setMode] = useState<Mode>("signin");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string>();
  const [error, setError] = useState<string>();

  useEffect(() => {
    if (auth.status === "authenticated") router.replace(safeRedirect(search.get("next"), auth.guest ? "/scan" : "/dashboard"));
  }, [auth.guest, auth.status, router, search]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true); setError(undefined); setMessage(undefined);
    try {
      if (mode === "signin") { if ((await auth.signIn(username, password)) === "new-password") { setMode("new-password"); setPassword(""); } }
      else if (mode === "new-password") await auth.setNewPassword(password);
      else if (mode === "request-reset") { await auth.requestPasswordReset(username); setMode("confirm-reset"); setMessage("If the account exists, a confirmation code has been sent."); }
      else { await auth.confirmPasswordReset(username, code, password); setMode("signin"); setMessage("Password updated. Sign in with the new password."); }
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Authentication could not be completed.");
    } finally { setBusy(false); }
  }

  return (
    <main id="main-content" className="auth-layout">
      <section className="auth-story"><p className="eyebrow">ANALYST ACCESS</p><h1>Review signals.<br /><span>Record judgment.</span></h1><p>Staff accounts are created by an administrator. Visitors can use the demo without one.</p><div className="auth-principle"><KeyRound aria-hidden="true" /><div><strong>Human authority</strong><span>Model recommendations and reviewer decisions remain separate records.</span></div></div></section>
      <section className="auth-card" aria-labelledby="auth-title">
        <p className="eyebrow">{copy[mode].eyebrow}</p>
        <h2 id="auth-title">{copy[mode].title}</h2>
        {auth.status === "configuration_error" ? <div className="notice error" role="alert">{auth.error}</div> : null}
        {message ? <div className="notice success" role="status">{message}</div> : null}
        {error ? <div className="notice error" role="alert">{error}</div> : null}
        <form onSubmit={submit} className="form-stack">
          {mode !== "new-password" ? <label>Email address<input type="email" autoComplete="username" value={username} onChange={(event) => setUsername(event.target.value)} required /></label> : null}
          {mode === "confirm-reset" ? <label>Confirmation code<input inputMode="numeric" autoComplete="one-time-code" value={code} onChange={(event) => setCode(event.target.value)} required /></label> : null}
          {mode !== "request-reset" ? <label>{mode === "signin" ? "Password" : "New password"}<input type="password" autoComplete={mode === "signin" ? "current-password" : "new-password"} minLength={mode === "signin" ? 1 : 12} value={password} onChange={(event) => setPassword(event.target.value)} required /></label> : null}
          <button className="button primary full" disabled={busy || auth.status === "configuration_error"} type="submit">{busy ? "Please wait…" : copy[mode].submit} <ArrowRight size={16} aria-hidden="true" /></button>
        </form>
        <button className="text-button" type="button" onClick={() => { setMode(mode === "signin" ? "request-reset" : "signin"); setError(undefined); }}>{mode === "signin" ? "Forgot your password?" : "Return to sign in"}</button>
        <p className="auth-divider">or</p>
        <DemoButton className="button secondary full" next={safeRedirect(search.get("next"), "/scan")} />
      </section>
    </main>
  );
}
