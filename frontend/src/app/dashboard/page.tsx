"use client";

import { ArrowRight, CheckCircle2, Files, Network, Scale } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { ProtectedPage } from "@/components/protected-page";
import { EmptyState, ErrorState, LoadingPanels, PageHeader, StatusPill } from "@/components/ui";
import { describeApiError } from "@/lib/api";
import { useApi } from "@/lib/auth";
import { formatDate, formatScore, titleCase } from "@/lib/format";
import type { Metrics } from "@/lib/schemas";

export default function DashboardPage() {
  const api = useApi();
  const [metrics, setMetrics] = useState<Metrics>();
  const [error, setError] = useState<string>();
  const [revision, setRevision] = useState(0);
  const load = useCallback(() => setRevision((value) => value + 1), []);

  useEffect(() => {
    const controller = new AbortController();
    api.metrics(controller.signal).then((value) => { setMetrics(value); setError(undefined); }).catch((cause) => { if (cause.name !== "AbortError") setError(describeApiError(cause)); });
    return () => controller.abort();
  }, [api, revision]);

  return <ProtectedPage><main id="main-content" className="page-shell"><PageHeader eyebrow="OPERATIONS" title="Review desk" description="Live queue state from stored backend records. Nothing on this page is a bundled operational metric." actions={<Link className="button primary" href="/scan">Start scan <ArrowRight size={16} /></Link>} />{error ? <ErrorState message={error} retry={load} /> : !metrics ? <LoadingPanels count={4} /> : <DashboardContent metrics={metrics} />}</main></ProtectedPage>;
}

function DashboardContent({ metrics }: { metrics: Metrics }) {
  const cards = [
    { label: "Scans", value: metrics.scans.total, note: `${metrics.scans.byStatus.running ?? 0} running`, icon: Network },
    { label: "Open cases", value: metrics.cases.byStatus.open ?? 0, note: `${metrics.cases.total} total`, icon: Files },
    { label: "Decisions", value: metrics.decisions.total, note: `${metrics.decisions.byValue.flag ?? 0} flagged`, icon: Scale },
    { label: "Completed scans", value: metrics.scans.byStatus.succeeded ?? 0, note: `${metrics.scans.byStatus.failed ?? 0} failed`, icon: CheckCircle2 },
  ];
  return <><section className="metric-grid" aria-label="Operational metrics">{cards.map(({ label, value, note, icon: Icon }) => <article className="metric-card" key={label}><Icon aria-hidden="true" /><span>{label}</span><strong>{value}</strong><small>{note}</small></article>)}</section><section className="split-grid"><article className="panel"><div className="panel-heading"><div><p className="eyebrow">RECENT SCANS</p><h2>Workflow activity</h2></div><Link className="text-link" href="/scan">Open scanner</Link></div>{metrics.recentScans.length ? <ul className="record-list">{metrics.recentScans.map((scan) => <li key={scan.scanId}><div><strong>{scan.scanId.slice(0, 12)}…</strong><span>{titleCase(scan.stage)} · {formatDate(scan.updatedAt)}</span></div><StatusPill value={scan.status} /></li>)}</ul> : <EmptyState title="No scans yet">Start with the bundled synthetic batch or a validated JSON upload.</EmptyState>}</article><article className="panel"><div className="panel-heading"><div><p className="eyebrow">CASE QUEUE</p><h2>Latest recommendations</h2></div><Link className="text-link" href="/cases">View all</Link></div>{metrics.recentCases.length ? <ul className="record-list">{metrics.recentCases.map((item) => <li key={item.caseId}><div><Link href={`/case?id=${item.caseId}`}><strong>{item.caseId.slice(0, 12)}…</strong></Link><span>{titleCase(item.pattern)} · {formatDate(item.createdAt)}</span></div><div className="score-stack"><strong>{formatScore(item.score)}</strong><StatusPill value={item.status} /></div></li>)}</ul> : <EmptyState title="Queue is clear">Cases appear only after the backend creates model recommendation records.</EmptyState>}</article></section></>;
}
