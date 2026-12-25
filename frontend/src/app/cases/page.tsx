"use client";

import { Filter, Search } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { FormEvent, Suspense, useEffect, useMemo, useState } from "react";

import { ProtectedPage } from "@/components/protected-page";
import { EmptyState, ErrorState, LoadingPanels, PageHeader, StatusPill } from "@/components/ui";
import { describeApiError } from "@/lib/api";
import { useApi } from "@/lib/auth";
import { formatDate, formatScore, titleCase } from "@/lib/format";
import type { CasePage } from "@/lib/schemas";

export default function CasesPage() {
  return <Suspense fallback={<main className="page-shell"><LoadingPanels /></main>}><CasesContent /></Suspense>;
}

function CasesContent() {
  const api = useApi(); const router = useRouter(); const searchParams = useSearchParams();
  const params = useMemo(() => new URLSearchParams(searchParams.toString()), [searchParams]);
  const [page, setPage] = useState<CasePage>(); const [error, setError] = useState<string>(); const [revision, setRevision] = useState(0);
  useEffect(() => { const controller = new AbortController(); const apiParams = new URLSearchParams(params); apiParams.set("limit", "12"); api.listCases(apiParams, controller.signal).then((value) => { setPage(value); setError(undefined); }).catch((cause) => { if (cause.name !== "AbortError") setError(describeApiError(cause)); }); return () => controller.abort(); }, [api, params, revision]);

  function applyFilters(event: FormEvent<HTMLFormElement>) { event.preventDefault(); const data = new FormData(event.currentTarget); const next = new URLSearchParams(); for (const [key, value] of data.entries()) if (String(value)) next.set(key, String(value)); router.push(`/cases?${next.toString()}`); }
  function nextPage() { if (!page?.nextCursor) return; const next = new URLSearchParams(params); next.set("cursor", page.nextCursor); router.push(`/cases?${next.toString()}`); }

  return <ProtectedPage><main id="main-content" className="page-shell"><PageHeader eyebrow="CASE QUEUE" title="Review recommendations" description="Filter server-side across opaque case metadata. Final decisions remain separate from model recommendations." />
    <form className="filter-bar" onSubmit={applyFilters} aria-label="Case filters"><label className="search-field"><span className="sr-only">Search case ID or account alias</span><Search size={16} aria-hidden="true" /><input name="search" defaultValue={params.get("search") ?? ""} placeholder="Case ID or display alias" /></label><label>Status<select name="status" defaultValue={params.get("status") ?? "open"}><option value="">All</option><option value="open">Open</option><option value="resolved">Resolved</option></select></label><label>Pattern<select name="pattern" defaultValue={params.get("pattern") ?? ""}><option value="">All</option>{["device_ring", "card_ring", "identity_ring", "payee_ring", "multi_identifier_ring", "loose_links", "single_account"].map((value) => <option key={value} value={value}>{titleCase(value)}</option>)}</select></label><label>Score band<select name="scoreBand" defaultValue={params.get("scoreBand") ?? ""}><option value="">All</option><option value="high">High · 75%+</option><option value="medium">Medium · 50–74%</option><option value="low">Low · below 50%</option></select></label><label>From<input name="dateFrom" type="date" defaultValue={params.get("dateFrom")?.slice(0, 10) ?? ""} /></label><label>To<input name="dateTo" type="date" defaultValue={params.get("dateTo")?.slice(0, 10) ?? ""} /></label><button className="button secondary compact" type="submit"><Filter size={15} /> Apply</button></form>
    {error ? <ErrorState message={error} retry={() => setRevision((value) => value + 1)} /> : !page ? <LoadingPanels /> : !page.items.length ? <EmptyState title="No cases match"><span>Adjust the server-side filters or start a synthetic scan.</span></EmptyState> : <><div className="case-grid">{page.items.map((item) => <Link className="case-card" href={`/case?id=${item.caseId}`} key={item.caseId}><div className="case-card-top"><StatusPill value={item.status} /><span>{formatDate(item.createdAt)}</span></div><strong className="case-score">{formatScore(item.score)}</strong><h2>{item.members.length} linked account{item.members.length === 1 ? "" : "s"}</h2><p>{titleCase(item.pattern)} · {titleCase(item.detection)} · led by {item.accountAlias}</p><div className="case-card-bottom"><span>Model {item.recommendation.modelVersion}</span><span>{item.evidence.length} evidence item{item.evidence.length === 1 ? "" : "s"}</span></div></Link>)}</div><div className="pagination"><span>Cursor-paginated results</span><button className="button secondary compact" type="button" disabled={!page.nextCursor} onClick={nextPage}>Next page</button></div></>}
  </main></ProtectedPage>;
}
