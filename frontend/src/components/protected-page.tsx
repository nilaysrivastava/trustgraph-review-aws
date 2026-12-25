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

  // Next.js keeps the scroll position when the new page's top is in view, but the sticky header covers that part.
  useEffect(() => {
    window.scrollTo({ top: 0, behavior: "instant" });
  }, [pathname]);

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
  return <>{auth.guest ? <GuestBar /> : null}{children}</>;
}

function GuestBar() {
  const { username, switchReviewer } = useAuth();
  return (
    <aside className="guest-bar" aria-label="Guest workspace">
      <p>You are <strong>{username}</strong> in a private workspace. Nobody else can see it, and it is deleted after a day.</p>
      <button className="text-button" type="button" onClick={switchReviewer}>Switch to the other reviewer</button>
    </aside>
  );
}
