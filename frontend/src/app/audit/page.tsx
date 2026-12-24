"use client";

import { Filter, Scale, Sparkles } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { FormEvent, Suspense, useEffect, useMemo, useState } from "react";

import { ProtectedPage } from "@/components/protected-page";
import { EmptyState, ErrorState, LoadingPanels, PageHeader } from "@/components/ui";
import { describeApiError } from "@/lib/api";
import { useApi } from "@/lib/auth";
import { formatDate, titleCase } from "@/lib/format";
import type { AuditPage } from "@/lib/schemas";

export default function AuditPageRoute() { return <Suspense fallback={<main className="page-shell"><LoadingPanels /></main>}><AuditContent /></Suspense>; }

function AuditContent() {
  const api = useApi(); const router = useRouter(); const searchParams = useSearchParams(); const params = useMemo(() => new URLSearchParams(searchParams.toString()), [searchParams]);
  const [page, setPage] = useState<AuditPage>(); const [error, setError] = useState<string>(); const [revision, setRevision] = useState(0);
  useEffect(() => { const controller = new AbortController(); const query = new URLSearchParams(params); query.set("limit", "20"); api.listAudit(query, controller.signal).then((value) => { setPage(value); setError(undefined); }).catch((cause) => { if (cause.name !== "AbortError") setError(describeApiError(cause)); }); return () => controller.abort(); }, [api, params, revision]);
  function apply(event: FormEvent<HTMLFormElement>) { event.preventDefault(); const data = new FormData(event.currentTarget); const next = new URLSearchParams(); for (const [key, value] of data.entries()) if (String(value)) next.set(key, String(value)); router.push(`/audit?${next.toString()}`); }
  function nextPage() { if (!page?.nextCursor) return; const next = new URLSearchParams(params); next.set("cursor", page.nextCursor); router.push(`/audit?${next.toString()}`); }
  return <ProtectedPage><main id="main-content" className="page-shell"><PageHeader eyebrow="AUDIT LEDGER" title="Trace every authority" description="A cursor-paginated event view that keeps system recommendations visibly distinct from human decisions." />
    <form className="filter-bar audit-filters" onSubmit={apply} aria-label="Audit filters"><label>Case ID<input name="caseId" defaultValue={params.get("caseId") ?? ""} /></label><label>Actor<input name="actorId" defaultValue={params.get("actorId") ?? ""} /></label><label>Event type<select name="eventType" defaultValue={params.get("eventType") ?? ""}><option value="">All</option><option value="MODEL_RECOMMENDATION_CREATED">Model recommendation</option><option value="HUMAN_DECISION_RECORDED">Human decision</option><option value="HUMAN_DECISION_OVERTURNED">Decision overturned</option><option value="SCAN_SUCCEEDED">Scan succeeded</option></select></label><label>From<input type="date" name="dateFrom" defaultValue={params.get("dateFrom")?.slice(0, 10) ?? ""} /></label><label>To<input type="date" name="dateTo" defaultValue={params.get("dateTo")?.slice(0, 10) ?? ""} /></label><button className="button secondary compact" type="submit"><Filter size={15} /> Apply</button></form>
    {error ? <ErrorState message={error} retry={() => setRevision((value) => value + 1)} /> : !page ? <LoadingPanels /> : !page.items.length ? <EmptyState title="No audit events"><span>No stored events match these filters.</span></EmptyState> : <><ol className="audit-timeline">{page.items.map((item) => { const human = item.eventType.startsWith("HUMAN_"); return <li key={item.auditId} className={human ? "human-event" : "system-event"}><div className="audit-icon">{human ? <Scale aria-hidden="true" /> : <Sparkles aria-hidden="true" />}</div><article><div className="audit-heading"><div><span>{human ? "Human authority" : "System event"}</span><h2>{titleCase(item.eventType)}</h2></div><time>{formatDate(item.occurredAt)}</time></div><dl><div><dt>Actor</dt><dd>{item.actorId}</dd></div>{item.caseId ? <div><dt>Case</dt><dd>{item.caseId}</dd></div> : null}{item.scanId ? <div><dt>Scan</dt><dd>{item.scanId}</dd></div> : null}</dl><div className="attribute-row">{Object.entries(item.attributes).map(([key, value]) => <span key={key}>{titleCase(key)}: <strong>{String(value)}</strong></span>)}</div></article></li>; })}</ol><div className="pagination"><span>Events are written in the same transaction as the change they describe and are never updated.</span><button className="button secondary compact" disabled={!page.nextCursor} type="button" onClick={nextPage}>Next page</button></div></>}
  </main></ProtectedPage>;
}
