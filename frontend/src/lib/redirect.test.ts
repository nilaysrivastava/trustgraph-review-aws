import { describe, expect, it } from "vitest";

import { safeRedirect } from "@/lib/redirect";

describe("safeRedirect", () => {
  it("keeps paths on this site", () => {
    expect(safeRedirect("/cases?status=open")).toBe("/cases?status=open");
  });

  it.each([null, "", "https://evil.example", "//evil.example", "/\\\\evil.example", "/\\evil.example", "javascript:alert(1)", "/\t/evil.example"])(
    "falls back for %s",
    (target) => {
      expect(safeRedirect(target)).toBe("/dashboard");
    },
  );
});
