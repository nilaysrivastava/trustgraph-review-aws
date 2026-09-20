import type { Page, Route } from "@playwright/test";

export const node = {
  id: "account-01",
  score: 0.84,
  pattern: "shared_device",
  evidenceIds: ["evidence-01"],
  status: "high_risk",
};

export const scan = {
  scanId: "scan-00000001",
  status: "succeeded",
  createdAt: "2026-09-18T08:00:00Z",
  updatedAt: "2026-09-18T08:01:00Z",
  source: "synthetic-demo",
  stage: "finalize scan",
  safeError: null,
  nodes: [node, { id: "account-02", score: 0.18, pattern: "normal", evidenceIds: [], status: "normal" }],
  edges: [{ source: "account-01", target: "account-02", weight: 2, sharedTypes: ["device"] }],
  evidenceIds: ["evidence-01"],
};

export const caseRecord = {
  caseId: "case-00000001",
  scanId: scan.scanId,
  accountAlias: node.id,
  status: "open",
  pattern: "shared_device",
  score: 0.84,
  createdAt: "2026-09-18T08:01:00Z",
  version: 0,
  evidence: [{
    evidenceId: "evidence-01",
    claim: "This account shares a tokenized device with another account.",
    sourceType: "graph_projection",
    sourceRef: scan.scanId,
    attributes: { degree: 3, sharedType: "device" },
  }],
  recommendation: {
    recommendationId: "recommendation-01",
    caseId: "case-00000001",
    createdAt: "2026-09-18T08:01:00Z",
    modelVersion: "structural-risk-v1",
    score: 0.84,
    recommendation: "review",
    evidenceIds: ["evidence-01"],
  },
  decision: null,
};

export const caseDetail = {
  ...caseRecord,
  precedents: [{
    caseId: "case-resolved-01",
    similarity: 0.77,
    decision: "clear",
    reason: "Independent review found an explained shared device.",
    provenance: { source: "resolved_case_embedding", modelVersion: "structural-risk-v1" },
  }],
};

export const metrics = {
  scans: { total: 3, byStatus: { succeeded: 2, running: 1, failed: 0 } },
  cases: { total: 1, byStatus: { open: 1 } },
  decisions: { total: 0, byValue: {} },
  recentScans: [{ scanId: scan.scanId, status: "succeeded", stage: "finalize scan", createdAt: scan.createdAt, updatedAt: scan.updatedAt }],
  recentCases: [{ caseId: caseRecord.caseId, status: "open", pattern: caseRecord.pattern, score: caseRecord.score, createdAt: caseRecord.createdAt }],
};

export const auditPage = {
  items: [{
    auditId: "audit-01",
    occurredAt: "2026-09-18T08:01:00Z",
    eventType: "MODEL_RECOMMENDATION_CREATED",
    actorId: "system",
    caseId: caseRecord.caseId,
    scanId: scan.scanId,
    attributes: { score: 0.84 },
  }],
  nextCursor: "opaque-next",
};

export async function authenticate(page: Page): Promise<void> {
  await page.addInitScript(() => window.localStorage.setItem("trustgraph-test-session", "analyst@example.test"));
}

export async function json(route: Route, body: unknown, status = 200): Promise<void> {
  await route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
}

export async function mockDefaultApi(page: Page): Promise<void> {
  await page.route("http://127.0.0.1:3001/**", async (route) => {
    const url = new URL(route.request().url());
    if (url.pathname === "/v1/metrics") return json(route, metrics);
    if (url.pathname === "/v1/cases") return json(route, { items: [caseRecord], nextCursor: "case-cursor" });
    if (url.pathname === `/v1/cases/${caseRecord.caseId}`) return json(route, caseDetail);
    if (url.pathname === `/v1/scans/${scan.scanId}`) return json(route, scan);
    if (url.pathname === "/v1/audit") return json(route, auditPage);
    return json(route, { code: "NOT_FOUND", message: "Fixture route not found.", requestId: "fixture-request" }, 404);
  });
}
