import { Archive, BrainCircuit, Cloud, Database, KeyRound, Network, ShieldCheck, Workflow } from "lucide-react";

import { PageHeader } from "@/components/ui";

const services = [
  ["Identity boundary", "Amazon Cognito", "Admin-created users with analyst or auditor roles. The webhook proves itself with a signature instead.", KeyRound],
  ["API boundary", "API Gateway + Lambda", "Strict request contracts, idempotency keys, body limits, throttling, and safe errors.", Cloud],
  ["Orchestration", "EventBridge + Step Functions", "Three retryable steps that pass only a scan ID. Undeliverable requests land in a dead-letter queue.", Workflow],
  ["Structural inference", "Lambda container + ECR", "A checksummed graph model served in numpy. Training code and PyTorch stay out of the image.", BrainCircuit],
  ["Records", "DynamoDB", "A decision, its case and its audit event commit in one transaction. IAM forbids editing audit items.", Database],
  ["Sanitized payloads", "Amazon S3", "Encrypted, private storage for tokenized batches, which expire after seven days.", Archive],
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
      <section className="split-grid"><article className="panel"><ShieldCheck aria-hidden="true" /><p className="eyebrow">PRIVACY FLOW</p><h2>Normalize → tokenize → persist</h2><ol className="number-list"><li>Direct identifiers enter a bounded request handler.</li><li>HMAC tokenization happens before logs, S3, DynamoDB, evidence, or Bedrock.</li><li>The UI receives short aliases, network structure, scores, and evidence.</li></ol></article><article className="panel"><Network aria-hidden="true" /><p className="eyebrow">COST RATIONALE</p><h2>Scale-to-zero demonstration</h2><p>Lambda, API Gateway, DynamoDB on-demand, S3, EventBridge, and Express workflows avoid an always-on service. Bedrock and inference run only when requested. Actual deployed cost is unmeasured because this repository has not been deployed.</p></article></section>
      <section className="boundary-panel architecture-limit"><div><p className="eyebrow">KNOWN LIMITS</p><h2>A target architecture, not deployed proof.</h2></div><p>The template validates, and every Lambda handler is tested against emulated AWS services. Live IAM, Cognito, Bedrock access, workflow execution, CloudWatch behavior, latency, and cost remain unverified until a controlled AWS deployment.</p></section>
    </main>
  );
}
