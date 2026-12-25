import { type GuestSession, guestSessionSchema } from "@/lib/schemas";

const KEY = "trustgraph-guest-session";

/** One visitor's private workspace, kept in this browser until it expires. `active` is the reviewer currently acting. */
export type StoredGuest = GuestSession & { active: 0 | 1 };

export function loadGuest(now = Date.now()): StoredGuest | undefined {
  try {
    const { active, ...session } = JSON.parse(window.localStorage.getItem(KEY) ?? "null") as StoredGuest;
    const parsed = guestSessionSchema.parse(session);
    return parsed.expiresAt * 1000 > now ? { ...parsed, active: active === 1 ? 1 : 0 } : undefined;
  } catch {
    return undefined;
  }
}

export function saveGuest(guest: StoredGuest | undefined): void {
  if (guest) window.localStorage.setItem(KEY, JSON.stringify(guest));
  else window.localStorage.removeItem(KEY);
}
