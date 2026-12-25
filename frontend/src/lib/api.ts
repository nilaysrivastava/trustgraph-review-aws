import { z } from "zod";

import { getPublicConfig } from "@/lib/env";
import {
  type AuditPage,
  auditPageSchema,
  type CaseDetail,
  type CasePage,
  caseDetailSchema,
  casePageSchema,
  type ChatResponse,
  chatResponseSchema,
  type Decision,
  decisionSchema,
  type GuestSession,
  guestSessionSchema,
  type Metrics,
  metricsSchema,
  type Scan,
  type ScanRequest,
  scanSchema,
} from "@/lib/schemas";

const errorSchema = z
  .object({ code: z.string(), message: z.string(), requestId: z.string(), details: z.array(z.record(z.string(), z.string())).optional() })
  .strict();

export type ApiErrorKind = "validation" | "unauthorized" | "forbidden" | "conflict" | "rate_limit" | "network" | "server" | "schema";

export class ApiError extends Error {
  constructor(
    message: string,
    readonly kind: ApiErrorKind,
    readonly status?: number,
    readonly requestId?: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

type TokenProvider = () => Promise<string | undefined>;

function errorKind(status: number): ApiErrorKind {
  if (status === 400 || status === 422) return "validation";
  if (status === 401) return "unauthorized";
  if (status === 403) return "forbidden";
  if (status === 409) return "conflict";
  if (status === 429) return "rate_limit";
  return "server";
}

export class ApiClient {
  /** Guests call the same routes as staff under their own prefix. */
  constructor(
    private readonly tokenProvider: TokenProvider,
    private readonly prefix: "/v1" | "/v1/guest" = "/v1",
  ) {}

  private async request<T>(path: string, schema: z.ZodType<T>, init: RequestInit = {}, signal?: AbortSignal): Promise<T> {
    const { apiUrl } = getPublicConfig();
    const token = await this.tokenProvider();
    const headers = new Headers(init.headers);
    headers.set("content-type", "application/json");
    headers.set("x-request-id", crypto.randomUUID());
    if (token) headers.set("authorization", `Bearer ${token}`);
    let response: Response;
    try {
      response = await fetch(`${apiUrl}${this.prefix}${path}`, { ...init, headers, signal, cache: "no-store" });
    } catch (error) {
      if (error instanceof DOMException && error.name === "AbortError") throw error;
      throw new ApiError("The API could not be reached. Check the connection and try again.", "network");
    }
    const raw: unknown = await response.json().catch(() => null);
    if (!response.ok) {
      const parsed = errorSchema.safeParse(raw);
      throw new ApiError(
        parsed.success ? parsed.data.message : `The request failed with status ${response.status}.`,
        errorKind(response.status),
        response.status,
        parsed.success ? parsed.data.requestId : undefined,
      );
    }
    const parsed = schema.safeParse(raw);
    if (!parsed.success) throw new ApiError("The API returned data that does not match the documented contract.", "schema");
    return parsed.data;
  }

  openGuestSession(): Promise<GuestSession> {
    return this.request("/session", guestSessionSchema, { method: "POST" });
  }

  metrics(signal?: AbortSignal): Promise<Metrics> {
    return this.request("/metrics", metricsSchema, {}, signal);
  }

  createScan(payload: ScanRequest, idempotencyKey: string, signal?: AbortSignal): Promise<Scan> {
    return this.request(
      "/scans",
      scanSchema,
      { method: "POST", headers: { "x-idempotency-key": idempotencyKey }, body: JSON.stringify(payload) },
      signal,
    );
  }

  getScan(scanId: string, signal?: AbortSignal): Promise<Scan> {
    return this.request(`/scans/${encodeURIComponent(scanId)}`, scanSchema, {}, signal);
  }

  listCases(params: URLSearchParams, signal?: AbortSignal): Promise<CasePage> {
    const query = params.toString();
    return this.request(`/cases${query ? `?${query}` : ""}`, casePageSchema, {}, signal);
  }

  getCase(caseId: string, signal?: AbortSignal): Promise<CaseDetail> {
    return this.request(`/cases/${encodeURIComponent(caseId)}`, caseDetailSchema, {}, signal);
  }

  decide(caseId: string, decision: "flag" | "clear", reason: string, expectedVersion: number): Promise<Decision> {
    return this.request(`/cases/${encodeURIComponent(caseId)}/decision`, decisionSchema, {
      method: "POST",
      body: JSON.stringify({ decision, reason, expectedVersion }),
    });
  }

  chat(caseId: string, question: string, signal?: AbortSignal): Promise<ChatResponse> {
    return this.request(
      `/cases/${encodeURIComponent(caseId)}/chat`,
      chatResponseSchema,
      { method: "POST", body: JSON.stringify({ question }) },
      signal,
    );
  }

  listAudit(params: URLSearchParams, signal?: AbortSignal): Promise<AuditPage> {
    const query = params.toString();
    return this.request(`/audit${query ? `?${query}` : ""}`, auditPageSchema, {}, signal);
  }
}

export function describeApiError(error: unknown): string {
  if (error instanceof ApiError) {
    const suffix = error.requestId ? ` Request ID: ${error.requestId}.` : "";
    return `${error.message}${suffix}`;
  }
  return "Something unexpected happened. Try again.";
}
