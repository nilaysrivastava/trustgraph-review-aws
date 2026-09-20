import Link from "next/link";

export default function NotFound() {
  return <main id="main-content" className="page-shell not-found"><p className="eyebrow">404 · NOT FOUND</p><h1>This path has no evidence.</h1><p>The requested workspace route does not exist.</p><Link className="button primary" href="/dashboard">Return to dashboard</Link></main>;
}
