import { AlertTriangle, RefreshCw } from "lucide-react";
import type { ReactNode } from "react";

export function PageHeader({ eyebrow, title, description, actions }: { eyebrow: string; title: string; description: string; actions?: ReactNode }) {
  return (
    <div className="page-header">
      <div><p className="eyebrow">{eyebrow}</p><h1>{title}</h1><p className="page-description">{description}</p></div>
      {actions ? <div className="header-actions">{actions}</div> : null}
    </div>
  );
}

export function ErrorState({ message, retry }: { message: string; retry?: () => void }) {
  return (
    <div className="notice error" role="alert">
      <AlertTriangle aria-hidden="true" />
      <div><strong>Unable to load this view</strong><p>{message}</p></div>
      {retry ? <button className="button secondary compact" type="button" onClick={retry}><RefreshCw size={15} aria-hidden="true" /> Retry</button> : null}
    </div>
  );
}

export function EmptyState({ title, children }: { title: string; children: ReactNode }) {
  return <div className="empty-state"><span className="empty-orbit" aria-hidden="true" /><h2>{title}</h2><p>{children}</p></div>;
}

export function LoadingPanels({ count = 3 }: { count?: number }) {
  return <div className="card-grid" aria-busy="true"><span className="sr-only">Loading</span>{Array.from({ length: count }, (_, index) => <div className="skeleton skeleton-card" key={index} />)}</div>;
}

export function StatusPill({ value }: { value: string }) {
  return <span className={`status-pill status-${value.toLowerCase().replaceAll("_", "-")}`}>{value.replaceAll("_", " ")}</span>;
}
