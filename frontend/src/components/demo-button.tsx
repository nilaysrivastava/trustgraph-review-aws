"use client";

import { ArrowRight } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { describeApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";

/** Opens a private guest workspace, or returns to the one already open in this browser. */
export function DemoButton({ className, next = "/scan" }: { className: string; next?: string }) {
  const auth = useAuth();
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();

  async function open() {
    setBusy(true); setError(undefined);
    try {
      if (auth.status !== "authenticated") await auth.startGuest();
      router.push(next);
    } catch (cause) {
      setError(describeApiError(cause)); setBusy(false);
    }
  }

  return (
    <>
      <button className={className} type="button" disabled={busy || auth.status === "loading"} onClick={() => void open()}>
        {busy ? "Opening your workspace…" : "Try the live demo"} <ArrowRight size={17} aria-hidden="true" />
      </button>
      {error ? <p className="field-error" role="alert">{error}</p> : null}
    </>
  );
}
