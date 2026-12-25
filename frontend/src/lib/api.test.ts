import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiClient, ApiError } from "@/lib/api";

const metrics = {
  scans: { total: 2, byStatus: { succeeded: 2 } },
  cases: { total: 1, byStatus: { open: 1 } },
  decisions: { total: 0, byValue: {} },
  recentScans: [],
  recentCases: [],
};

describe("ApiClient", () => {
  beforeEach(() => vi.restoreAllMocks());

  it("attaches a Cognito token and validates successful responses", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify(metrics), { status: 200, headers: { "content-type": "application/json" } }),
    );
    const client = new ApiClient(async () => "access-token");

    await expect(client.metrics()).resolves.toEqual(metrics);
    const headers = new Headers(fetchMock.mock.calls[0][1]?.headers);
    expect(headers.get("authorization")).toBe("Bearer access-token");
    expect(headers.get("x-request-id")).toBeTruthy();
  });

  it("sends guest requests only to the guest routes", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async () => new Response(JSON.stringify(metrics), { status: 200 }));
    await new ApiClient(async () => "guest-token", "/v1/guest").metrics();
    await new ApiClient(async () => "staff-token").metrics();
    expect(fetchMock.mock.calls.map(([url]) => new URL(String(url)).pathname)).toEqual(["/v1/guest/metrics", "/v1/metrics"]);
  });

  it("does not invent values when the API schema is wrong", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({ scans: 99 }), { status: 200 }));
    const client = new ApiClient(async () => undefined);

    await expect(client.metrics()).rejects.toMatchObject({ kind: "schema" } satisfies Partial<ApiError>);
  });

  it("maps a structured concurrency error", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify({ code: "CONFLICT", message: "Case changed.", requestId: "req-1" }), { status: 409 }),
    );
    const client = new ApiClient(async () => "token");

    await expect(client.decide("case-1", "flag", "A sufficiently long reason.", 0)).rejects.toMatchObject({
      kind: "conflict",
      requestId: "req-1",
    } satisfies Partial<ApiError>);
  });

  it("reports network failures without exposing transport details", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new TypeError("private transport detail"));
    const client = new ApiClient(async () => "token");

    await expect(client.metrics()).rejects.toMatchObject({ kind: "network" } satisfies Partial<ApiError>);
  });
});
