"use client";

import { usePathname, useRouter } from "next/navigation";
import { type ReactNode, useEffect } from "react";

import { useAuth } from "@/lib/auth";

export function ProtectedPage({ children }: { children: ReactNode }) {
  const auth = useAuth();
  const router = useRouter();
  const pathname = usePathname();

  useEffect(() => {
    if (auth.status === "anonymous") router.replace(`/login?next=${encodeURIComponent(pathname)}`);
  }, [auth.status, pathname, router]);

  if (auth.status === "loading" || auth.status === "anonymous") {
    return (
      <main className="page-shell" aria-busy="true">
        <div className="skeleton skeleton-title" />
        <div className="skeleton skeleton-panel" />
        <span className="sr-only">Restoring analyst session</span>
      </main>
    );
  }
  if (auth.status === "configuration_error") {
    return (
      <main className="page-shell">
        <div className="notice error" role="alert">
          <strong>Configuration required</strong>
          <p>{auth.error}</p>
        </div>
      </main>
    );
  }
  return children;
}
