/** Accept only paths on this site. `//evil.example` and `/\\evil.example` are absolute URLs to a browser. */
export function safeRedirect(target: string | null, fallback = "/dashboard"): string {
  if (!target || !target.startsWith("/")) return fallback;
  const base = "https://same-site.invalid";
  try {
    const url = new URL(target, base);
    return url.origin === base ? `${url.pathname}${url.search}${url.hash}` : fallback;
  } catch {
    return fallback;
  }
}
