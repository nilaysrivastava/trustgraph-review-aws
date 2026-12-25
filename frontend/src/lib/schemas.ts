import { z } from "zod";

const attributesSchema = z.record(z.string(), z.union([z.string(), z.number(), z.boolean()]));

export const paymentEventSchema = z
  .object({
    eventId: z.string().min(1).max(128),
    occurredAt: z.string().datetime({ offset: true }),
    accountAlias: z.string().min(1).max(256),
    amountPaise: z.number().int().min(0).max(1_000_000_000),
    currency: z.literal("INR"),
    email: z.string().max(320).optional(),
    contact: z.string().max(64).optional(),
    deviceId: z.string().max(256).optional(),
    cardFingerprint: z.string().max(256).optional(),
    ip: z.string().max(64).optional(),
    vpa: z.string().max(256).optional(),
    beneficiaryAlias: z.string().max(256).optional(),
  })
  .strict();

export const scanRequestSchema = z
  .object({ source: z.string().min(1).max(64), events: z.array(paymentEventSchema).min(1).max(500) })
  .strict();

export const nodeSchema = z
  .object({
    id: z.string(),
    score: z.number().min(0).max(1),
    status: z.enum(["normal", "review", "high_risk"]),
    caseId: z.string().nullable(),
  })
  .strict();

export const edgeSchema = z
  .object({ source: z.string(), target: z.string(), weight: z.number().int(), sharedTypes: z.array(z.string()) })
  .strict();

export const scanSchema = z
  .object({
    scanId: z.string(),
    status: z.enum(["queued", "running", "succeeded", "failed"]),
    createdAt: z.string(),
    updatedAt: z.string(),
    source: z.string(),
    stage: z.string(),
    safeError: z.string().nullable().optional(),
    nodes: z.array(nodeSchema),
    edges: z.array(edgeSchema),
    linksOmitted: z.number().int(),
    caseIds: z.array(z.string()),
  })
  .strict();

export const evidenceSchema = z
  .object({ evidenceId: z.string(), claim: z.string(), sourceType: z.string(), attributes: attributesSchema })
  .strict();

export const recommendationSchema = z
  .object({
    recommendationId: z.string(),
    caseId: z.string(),
    createdAt: z.string(),
    modelVersion: z.string(),
    score: z.number().min(0).max(1),
    recommendation: z.enum(["review", "no_review"]),
    evidenceIds: z.array(z.string()),
  })
  .strict();

export const decisionSchema = z
  .object({
    decisionId: z.string(),
    caseId: z.string(),
    createdAt: z.string(),
    reviewerId: z.string(),
    decision: z.enum(["flag", "clear"]),
    reason: z.string(),
    version: z.number().int(),
  })
  .strict();

export const caseSchema = z
  .object({
    caseId: z.string(),
    scanId: z.string(),
    accountAlias: z.string(),
    members: z.array(z.string()).min(1),
    status: z.enum(["open", "resolved"]),
    detection: z.enum(["known_pattern", "novel_structure"]),
    pattern: z.string(),
    score: z.number().min(0).max(1),
    createdAt: z.string(),
    version: z.number().int(),
    evidence: z.array(evidenceSchema),
    recommendation: recommendationSchema,
    decision: decisionSchema.nullable().optional(),
  })
  .strict();

export const precedentSchema = z
  .object({
    caseId: z.string(),
    similarity: z.number(),
    decision: z.enum(["flag", "clear"]).nullable(),
    reason: z.string().nullable(),
    provenance: z.object({ source: z.string(), modelVersion: z.string() }).strict(),
  })
  .strict();

export const caseDetailSchema = caseSchema.extend({ precedents: z.array(precedentSchema) }).strict();
export const casePageSchema = z.object({ items: z.array(caseSchema), nextCursor: z.string().nullable() }).strict();

export const auditRecordSchema = z
  .object({
    auditId: z.string(),
    occurredAt: z.string(),
    eventType: z.string(),
    actorId: z.string(),
    caseId: z.string().nullable().optional(),
    scanId: z.string().nullable().optional(),
    attributes: attributesSchema,
  })
  .strict();
export const auditPageSchema = z.object({ items: z.array(auditRecordSchema), nextCursor: z.string().nullable() }).strict();

const countGroupSchema = z.object({ total: z.number().int().nonnegative(), byStatus: z.record(z.string(), z.number().int()) }).strict();
const recentScanSchema = z
  .object({ scanId: z.string(), status: scanSchema.shape.status, stage: z.string(), createdAt: z.string(), updatedAt: z.string() })
  .strict();
const recentCaseSchema = z
  .object({ caseId: z.string(), status: caseSchema.shape.status, pattern: z.string(), score: z.number(), createdAt: z.string() })
  .strict();
export const metricsSchema = z
  .object({
    scans: countGroupSchema,
    cases: countGroupSchema,
    decisions: z.object({ total: z.number().int().nonnegative(), byValue: z.record(z.string(), z.number().int()) }).strict(),
    recentScans: z.array(recentScanSchema).max(5),
    recentCases: z.array(recentCaseSchema).max(5),
  })
  .strict();

export const chatResponseSchema = z
  .object({
    answer: z.string(),
    evidenceIds: z.array(z.string()),
    source: z.enum(["bedrock", "evidence_gate", "deterministic_fallback"]),
  })
  .strict();

export const guestSessionSchema = z
  .object({ expiresAt: z.number().int(), reviewers: z.array(z.object({ id: z.string(), token: z.string() }).strict()).length(2) })
  .strict();

export type GuestSession = z.infer<typeof guestSessionSchema>;
export type ScanRequest = z.infer<typeof scanRequestSchema>;
export type Scan = z.infer<typeof scanSchema>;
export type GraphNode = z.infer<typeof nodeSchema>;
export type GraphEdge = z.infer<typeof edgeSchema>;
export type Case = z.infer<typeof caseSchema>;
export type CaseDetail = z.infer<typeof caseDetailSchema>;
export type CasePage = z.infer<typeof casePageSchema>;
export type Metrics = z.infer<typeof metricsSchema>;
export type AuditPage = z.infer<typeof auditPageSchema>;
export type ChatResponse = z.infer<typeof chatResponseSchema>;
export type Decision = z.infer<typeof decisionSchema>;
