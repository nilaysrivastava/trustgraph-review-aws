"use client";

import { useId, useMemo, useState } from "react";

import { StatusPill } from "@/components/ui";
import { formatScore } from "@/lib/format";
import { layoutClusters } from "@/lib/layout";
import type { GraphEdge, GraphNode } from "@/lib/schemas";

type Props = { nodes: GraphNode[]; edges: GraphEdge[]; linksOmitted?: number; selectedId?: string; onSelect?: (node: GraphNode) => void };

export function NetworkGraph({ nodes, edges, linksOmitted = 0, selectedId, onSelect }: Props) {
  const [showTable, setShowTable] = useState(false);
  const id = useId();
  const { positions, width, height, unlinked } = useMemo(() => layoutClusters(nodes, edges, selectedId), [nodes, edges, selectedId]);
  const labelled = positions.size <= 24;
  const notes = [
    unlinked ? `${unlinked} accounts without links are listed in the table only` : "",
    linksOmitted ? `${linksOmitted} weaker links not shown` : "",
  ].filter(Boolean);

  return (
    <div className="graph-shell">
      <div className="graph-toolbar">
        <div>
          <strong>Shared-identifier network</strong>
          <p>{nodes.length} accounts · {edges.length} links</p>
          {notes.length ? <p>{notes.join(" · ")}</p> : null}
        </div>
        <button className="text-button" type="button" aria-expanded={showTable} onClick={() => setShowTable(!showTable)}>{showTable ? "Hide" : "Show"} accessible table</button>
      </div>
      <svg className="network-graph" viewBox={`0 0 ${width} ${height}`} role="group" aria-labelledby={`${id}-title ${id}-description`}>
        <title id={`${id}-title`}>Account network</title>
        <desc id={`${id}-description`}>Each group of linked accounts is drawn separately, flagged groups first. Select an account for details.</desc>
        {edges.map((edge) => {
          const source = positions.get(edge.source);
          const target = positions.get(edge.target);
          if (!source || !target) return null;
          return <line key={`${edge.source}-${edge.target}`} x1={source.x} y1={source.y} x2={target.x} y2={target.y} strokeWidth={Math.min(1 + edge.sharedTypes.length * 0.6, 4)} className="graph-edge"><title>{`${edge.source} and ${edge.target} share ${edge.sharedTypes.join(", ")}`}</title></line>;
        })}
        {nodes.map((node) => {
          const point = positions.get(node.id);
          if (!point) return null;
          const selected = selectedId === node.id;
          return (
            <g key={node.id} className={`graph-node node-${node.status} ${selected ? "selected" : ""}`} role="button" tabIndex={0} aria-pressed={selected} aria-label={`${node.id}, ${node.status.replace("_", " ")}, score ${formatScore(node.score)}`} onClick={() => onSelect?.(node)} onKeyDown={(event) => { if (event.key === "Enter" || event.key === " ") { event.preventDefault(); onSelect?.(node); } }}>
              <circle cx={point.x} cy={point.y} r={selected ? 14 : 10} />
              {labelled || node.caseId ? <text x={point.x} y={point.y + 23} textAnchor="middle">{node.id.replace("account-", "A").replace("history-", "H")}</text> : null}
            </g>
          );
        })}
      </svg>
      {showTable ? (
        <div className="table-wrap"><table><caption className="sr-only">Accessible account network alternative</caption><thead><tr><th scope="col">Account</th><th scope="col">Status</th><th scope="col">Score</th><th scope="col">Linked to</th></tr></thead><tbody>{nodes.map((node) => <tr key={node.id}><td><button className="table-link" type="button" onClick={() => onSelect?.(node)}>{node.id}</button></td><td><StatusPill value={node.status} /></td><td>{formatScore(node.score)}</td><td>{edges.filter((edge) => edge.source === node.id || edge.target === node.id).length}</td></tr>)}</tbody></table></div>
      ) : null}
    </div>
  );
}
