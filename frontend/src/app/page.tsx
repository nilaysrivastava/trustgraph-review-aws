import { ArrowRight, BrainCircuit, Network, Scale, ShieldCheck } from "lucide-react";
import Link from "next/link";

import { DemoButton } from "@/components/demo-button";

const steps = [
  { number: "01", title: "Project relationships", copy: "Tokenized shared identifiers become an account network inside the backend—not in the browser." },
  { number: "02", title: "Surface evidence", copy: "A graph model scores each account, groups linked ones into a single case, and shows what the score would be without each link." },
  { number: "03", title: "Keep human authority", copy: "A reviewer flags or clears the group with a reason. Only a different person can overturn it, and both decisions stay on record." },
];

export default function HomePage() {
  return (
    <main id="main-content">
      <section className="landing-hero shell">
        <div className="hero-copy">
          <p className="eyebrow">NETWORK RISK · HUMAN DECISION</p>
          <h1>Investigate the structure <span>between ordinary events.</span></h1>
          <p className="lede">A focused workspace for risk analysts to inspect server-produced relationship signals, question bounded evidence, and retain final authority.</p>
          <div className="actions"><DemoButton className="button primary" /><Link className="button secondary" href="/login">Sign in as staff</Link></div>
          <div className="truth-note"><ShieldCheck size={17} aria-hidden="true" /><span>No sign-up. You get a private workspace with fictional payments, and it is deleted after a day.</span></div>
        </div>
        <div className="hero-network" aria-hidden="true"><span className="orbit orbit-a" /><span className="orbit orbit-b" /><span className="node n1" /><span className="node n2" /><span className="node n3" /><span className="node n4" /><div className="signal-card"><Network size={17} /><span>Relationship evidence</span><strong>Human review required</strong></div></div>
      </section>

      <section className="section shell" aria-labelledby="workflow-title"><p className="eyebrow">A CONTROLLED REVIEW LOOP</p><h2 id="workflow-title">Three steps. One accountable decision.</h2><div className="step-grid">{steps.map((step) => <article className="step-card" key={step.number}><span>{step.number}</span><h3>{step.title}</h3><p>{step.copy}</p></article>)}</div></section>

      <section className="architecture-strip"><div className="shell architecture-strip-inner"><div><p className="eyebrow">AWS-NATIVE, SERVERLESS-FIRST</p><h2>Evidence moves. Identifiers do not.</h2><p>Amplify serves these pages and Cognito signs staff in at an API Gateway boundary. Lambda, EventBridge, and Step Functions coordinate tokenized processing across DynamoDB, S3, and a versioned model.</p><Link className="text-link" href="/architecture">Inspect the architecture <ArrowRight size={15} aria-hidden="true" /></Link></div><div className="service-stack" aria-label="AWS service responsibilities"><span><ShieldCheck /> Cognito identity</span><span><Network /> Step Functions workflow</span><span><BrainCircuit /> Versioned inference</span><span><Scale /> Separate human decision</span></div></div></section>

      <section className="section shell boundary-panel"><div><p className="eyebrow">DEMONSTRATION BOUNDARY</p><h2>Useful because it is explicit about what it cannot prove.</h2></div><p>Every account here is synthetic. Results compare methods on generated data and do not transfer to real customers. This is a demonstration, not a production fraud system: no payment-provider partnership, compliance certification, or production-accuracy claim is implied.</p></section>
    </main>
  );
}
