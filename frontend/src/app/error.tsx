"use client";

import { useEffect } from "react";

import { ErrorState } from "@/components/ui";

export default function GlobalError({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  useEffect(() => { console.error("Route rendering failed", error.name); }, [error]);
  return <main id="main-content" className="page-shell"><ErrorState message="This route could not be rendered safely." retry={reset} /></main>;
}
