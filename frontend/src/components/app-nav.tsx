"use client";

import { Menu, Network, X } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState } from "react";

import { useAuth } from "@/lib/auth";

const links = [
  ["Dashboard", "/dashboard"],
  ["New scan", "/scan"],
  ["Cases", "/cases"],
  ["Audit", "/audit"],
  ["Architecture", "/architecture"],
] as const;

export function AppNav() {
  const pathname = usePathname();
  const auth = useAuth();
  const [open, setOpen] = useState(false);

  return (
    <header className="app-header">
      <div className="nav-inner">
        <Link className="brand" href="/" aria-label="TrustGraph Review home">
          <span className="brand-mark"><Network size={18} aria-hidden="true" /></span>
          TrustGraph <span>Review</span>
        </Link>
        <button className="menu-button" type="button" aria-expanded={open} aria-controls="primary-menu" onClick={() => setOpen(!open)}>
          {open ? <X aria-hidden="true" /> : <Menu aria-hidden="true" />}
          <span className="sr-only">Toggle navigation</span>
        </button>
        <nav id="primary-menu" className={open ? "nav-links open" : "nav-links"} aria-label="Primary">
          {links.map(([label, href]) => (
            <Link key={href} href={href} aria-current={pathname === href ? "page" : undefined} onClick={() => setOpen(false)}>
              {label}
            </Link>
          ))}
          {auth.status === "authenticated" ? (
            <button className="nav-signout" type="button" onClick={() => void auth.signOut()}>{auth.guest ? "End demo" : "Sign out"}</button>
          ) : (
            <Link href="/login">Sign in</Link>
          )}
        </nav>
      </div>
    </header>
  );
}
