import { Archive, BrainCircuit, Cloud, Database, KeyRound, Network, ShieldCheck, Workflow } from "lucide-react";

import { PageHeader } from "@/components/ui";

const services = [
  ["Identity boundary", "Amazon Cognito", "JWT authorizes analyst routes; the webhook uses a separate HMAC boundary.", KeyRound],
  ["API boundary", "API Gateway + Lambda", "Strict request contracts, correlation IDs, body limits, and safe errors.", Cloud],
  ["Orchestration", "EventBridge + Step Functions", "An Express workflow coordinates bounded scan stages and persists safe failures.", Workflow],
  ["Structural inference", "Lambda container + ECR", "A versioned bundle is loaded for inference; online code never trains.", BrainCircuit],
  ["Records", "DynamoDB", "Single-table queries store scans, cases, separate recommendations, decisions, and audit events.", Database],
  ["Sanitized payloads", "Amazon S3", "Encrypted, private, versioned storage receives tokenized payloads only.", Archive],
] as const;

export default function ArchitecturePage() {
  return (
    <main id="main-content" className="page-shell">
      <PageHeader eyebrow="AWS ARCHITECTURE" title="Serverless by default. Human by design." description="The implemented target architecture keeps identifiers behind a tokenization boundary and final authority outside the model." />
      <section className="architecture-map" aria-label="AWS architecture data flow" tabIndex={0}>
        <div className="arch-node frontend-node"><span>01</span><strong>Amplify</strong><small>Next.js analyst UI</small></div><i aria-hidden="true">→</i>
        <div className="arch-node"><span>02</span><strong>Cognito</strong><small>Reviewer identity</small></div><i aria-hidden="true">→</i>
        <div className="arch-node"><span>03</span><strong>API Gateway</strong><small>HTTP API boundary</small></div><i aria-hidden="true">→</i>
        <div className="arch-cluster"><div className="arch-node accent"><span>04</span><strong>Lambda</strong><small>Validate + tokenize</small></div><div className="arch-node accent"><span>05</span><strong>EventBridge</strong><small>Scan request</small></div><div className="arch-node accent"><span>06</span><strong>Step Functions</strong><small>Express workflow</small></div></div><i aria-hidden="true">→</i>
        <div className="arch-cluster"><div className="arch-node violet"><strong>DynamoDB</strong><small>Case + audit records</small></div><div className="arch-node violet"><strong>S3</strong><small>Sanitized payloads</small></div><div className="arch-node violet"><strong>Inference</strong><small>ECR image Lambda</small></div><div className="arch-node violet"><strong>Bedrock</strong><small>Evidence narration</small></div></div>
      </section>
      <section className="section"><p className="eyebrow">SERVICE RESPONSIBILITIES</p><h2>Small boundaries, explicit jobs.</h2><div className="service-grid">{services.map(([label, name, copy, Icon]) => <article className="service-card" key={name}><Icon aria-hidden="true" /><span>{label}</span><h3>{name}</h3><p>{copy}</p></article>)}</div></section>
      <section className="split-grid"><article className="panel"><ShieldCheck aria-hidden="true" /><p className="eyebrow">PRIVACY FLOW</p><h2>Normalize → tokenize → persist</h2><ol className="number-list"><li>Direct identifiers enter a bounded request handler.</li><li>HMAC tokenization happens before logs, S3, DynamoDB, evidence, or Bedrock.</li><li>The UI receives short opaque aliases, network structure, scores, and evidence IDs.</li></ol></article><article className="panel"><Network aria-hidden="true" /><p className="eyebrow">COST RATIONALE</p><h2>Scale-to-zero demonstration</h2><p>Lambda, API Gateway, DynamoDB on-demand, S3, EventBridge, and Express workflows avoid an always-on service. Bedrock and inference run only when requested. Actual deployed cost is unmeasured because this repository has not been deployed.</p></article></section>
      <section className="boundary-panel architecture-limit"><div><p className="eyebrow">KNOWN LIMITS</p><h2>A target architecture, not deployed proof.</h2></div><p>The SAM template validates locally and the ARM64 inference image builds locally. Live IAM, Cognito, Bedrock access, workflow execution, CloudWatch behavior, latency, and cost remain unverified until a controlled AWS deployment.</p></section>
    </main>
  );
}
