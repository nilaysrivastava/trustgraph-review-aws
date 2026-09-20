"use client";

import { FileJson, Play, Upload } from "lucide-react";
import { ChangeEvent, useEffect, useRef, useState } from "react";

import { NetworkGraph } from "@/components/network-graph";
import { ProtectedPage } from "@/components/protected-page";
import { ErrorState, PageHeader, StatusPill } from "@/components/ui";
import { describeApiError } from "@/lib/api";
import { useApi } from "@/lib/auth";
import { formatScore, titleCase } from "@/lib/format";
import { type GraphNode, type Scan, type ScanRequest, scanRequestSchema } from "@/lib/schemas";

const stages = ["validate", "sanitize/tokenize", "persist input", "project graph", "build features", "invoke versioned inference", "extract deterministic evidence", "create cases", "finalize scan"];

export default function ScanPage() {
  const api = useApi();
  const [payload, setPayload] = useState<ScanRequest>();
  const [sourceLabel, setSourceLabel] = useState("No input selected");
  const [validation, setValidation] = useState<string>();
  const [scan, setScan] = useState<Scan>();
  const [selected, setSelected] = useState<GraphNode>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  const pollController = useRef<AbortController | undefined>(undefined);
  const idempotencyKey = useRef<string | undefined>(undefined);

  useEffect(() => () => pollController.current?.abort(), []);

  async function chooseDemo() {
    setValidation(undefined); setError(undefined);
    try { const response = await fetch("/synthetic-payments.json"); const parsed = scanRequestSchema.parse(await response.json()); setPayload(parsed); idempotencyKey.current = crypto.randomUUID(); setSourceLabel("Bundled synthetic payment batch"); }
    catch { setValidation("The bundled fixture could not be validated."); }
  }

  async function upload(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    if (!file) return;
    setValidation(undefined); setError(undefined);
    if (file.size > 256 * 1024) { setValidation("File exceeds the 256 KB request limit."); return; }
    try { const parsed = scanRequestSchema.parse(JSON.parse(await file.text())); setPayload(parsed); idempotencyKey.current = crypto.randomUUID(); setSourceLabel(file.name); }
    catch { setPayload(undefined); setValidation("JSON must match the documented scan contract and contain 1–500 valid INR events."); }
  }

  async function startScan() {
    if (!payload || busy) return;
    pollController.current?.abort();
    const controller = new AbortController(); pollController.current = controller;
    setBusy(true); setError(undefined); setScan(undefined); setSelected(undefined);
    try {
      idempotencyKey.current ??= crypto.randomUUID();
      let current = await api.createScan(payload, idempotencyKey.current, controller.signal); setScan(current);
      let delay = 800;
      for (let attempt = 0; attempt < 20 && (current.status === "queued" || current.status === "running"); attempt += 1) {
        await new Promise((resolve) => setTimeout(resolve, delay));
        if (controller.signal.aborted) return;
        current = await api.getScan(current.scanId, controller.signal); setScan(current); delay = Math.min(Math.round(delay * 1.5), 5_000);
      }
      if (current.status === "queued" || current.status === "running") setError("Polling stopped after the bounded wait. You can safely start a fresh request or revisit the scan later.");
    } catch (cause) { if (!(cause instanceof DOMException && cause.name === "AbortError")) setError(describeApiError(cause)); }
    finally { setBusy(false); }
  }

  const stageIndex = scan ? Math.max(stages.indexOf(scan.stage), 0) : -1;
  return <ProtectedPage><main id="main-content" className="page-shell"><PageHeader eyebrow="NEW INVESTIGATION" title="Project a synthetic network" description="Input is validated here, then tokenized, scored, and evidenced by the backend. The browser never assigns risk." />
    <section className="scan-input-grid"><article className="panel"><div className="panel-heading"><div><p className="eyebrow">01 · INPUT</p><h2>Choose a source</h2></div><FileJson aria-hidden="true" /></div><div className="source-options"><button type="button" className="source-card" onClick={() => void chooseDemo()}><Play aria-hidden="true" /><strong>Bundled synthetic batch</strong><span>Four fictional INR events using documentation IP ranges.</span></button><label className="source-card upload-card"><Upload aria-hidden="true" /><strong>Upload JSON</strong><span>Strict contract · max 256 KB · 1–500 events</span><input className="sr-only" type="file" accept="application/json,.json" onChange={(event) => void upload(event)} /></label></div>{validation ? <p className="field-error" role="alert">{validation}</p> : null}<div className="preview-row"><div><span>Selected input</span><strong>{sourceLabel}</strong></div><div><span>Events</span><strong>{payload?.events.length ?? "—"}</strong></div></div><button className="button primary full" type="button" disabled={!payload || busy} onClick={() => void startScan()}>{busy ? "Workflow running…" : "Start backend scan"}</button></article>
    <article className="panel workflow-panel"><div className="panel-heading"><div><p className="eyebrow">02 · WORKFLOW</p><h2>Server state</h2></div>{scan ? <StatusPill value={scan.status} /> : null}</div><ol className="stage-list">{stages.map((stage, index) => <li key={stage} className={index < stageIndex || scan?.status === "succeeded" ? "complete" : index === stageIndex ? "active" : ""}><span>{index + 1}</span><div><strong>{titleCase(stage)}</strong><small>{index === stageIndex ? "Current backend stage" : index < stageIndex ? "Completed" : "Pending"}</small></div></li>)}</ol>{scan?.status === "failed" ? <div className="notice error" role="alert">{scan.safeError || "The workflow failed safely."}</div> : null}</article></section>
    {error ? <ErrorState message={error} /> : null}
    {scan?.status === "succeeded" ? <section className="result-grid"><NetworkGraph nodes={scan.nodes} edges={scan.edges} selectedId={selected?.id} onSelect={setSelected} /><aside className="panel evidence-panel"><p className="eyebrow">SELECTED NODE</p>{selected ? <><h2>{selected.id}</h2><div className="score-hero"><strong>{formatScore(selected.score)}</strong><StatusPill value={selected.status} /></div><dl><div><dt>Pattern</dt><dd>{titleCase(selected.pattern)}</dd></div><div><dt>Evidence IDs</dt><dd>{selected.evidenceIds.join(", ")}</dd></div></dl><p className="muted">Score, pattern, status, and evidence references are returned by the scan API.</p></> : <div className="empty-inline"><span className="empty-orbit" /><h2>Select a node</h2><p>Use the graph or its accessible table to inspect server-returned evidence references.</p></div>}</aside></section> : null}
  </main></ProtectedPage>;
}
