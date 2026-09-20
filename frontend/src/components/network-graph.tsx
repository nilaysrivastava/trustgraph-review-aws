"use client";

import { useMemo, useState } from "react";

import { formatScore, titleCase } from "@/lib/format";
import type { GraphEdge, GraphNode } from "@/lib/schemas";
import { StatusPill } from "@/components/ui";

export function NetworkGraph({ nodes, edges, selectedId, onSelect }: { nodes: GraphNode[]; edges: GraphEdge[]; selectedId?: string; onSelect?: (node: GraphNode) => void }) {
  const [showTable, setShowTable] = useState(false);
  const positions = useMemo(() => {
    const center = 210;
    const radius = nodes.length <= 1 ? 0 : 145;
    return Object.fromEntries(nodes.map((node, index) => [node.id, { x: center + Math.cos((index / nodes.length) * Math.PI * 2 - Math.PI / 2) * radius, y: center + Math.sin((index / nodes.length) * Math.PI * 2 - Math.PI / 2) * radius }]));
  }, [nodes]);

  return (
    <div className="graph-shell">
      <div className="graph-toolbar"><div><strong>Account projection</strong><p>{nodes.length} nodes · {edges.length} shared-identifier edges</p></div><button className="text-button" type="button" aria-expanded={showTable} onClick={() => setShowTable(!showTable)}>{showTable ? "Hide" : "Show"} accessible table</button></div>
      <svg className="network-graph" viewBox="0 0 420 420" role="group" aria-labelledby="graph-title graph-description">
        <title id="graph-title">Server-produced account network</title>
        <desc id="graph-description">Nodes use server-returned status and scores. Select a node for its evidence references.</desc>
        {edges.map((edge) => {
          const source = positions[edge.source];
          const target = positions[edge.target];
          if (!source || !target) return null;
          return <line key={`${edge.source}-${edge.target}`} x1={source.x} y1={source.y} x2={target.x} y2={target.y} className="graph-edge"><title>{edge.source} to {edge.target}; weight {edge.weight}; shared {edge.sharedTypes.join(", ")}</title></line>;
        })}
        {nodes.map((node) => {
          const point = positions[node.id];
          return (
            <g key={node.id} className={`graph-node node-${node.status} ${selectedId === node.id ? "selected" : ""}`} role="button" tabIndex={0} aria-label={`${node.id}, ${node.status}, score ${formatScore(node.score)}`} onClick={() => onSelect?.(node)} onKeyDown={(event) => { if (event.key === "Enter" || event.key === " ") { event.preventDefault(); onSelect?.(node); } }}>
              <circle cx={point.x} cy={point.y} r={selectedId === node.id ? 17 : 13} />
              <text x={point.x} y={point.y + 28} textAnchor="middle">{node.id.replace("account-", "A")}</text>
            </g>
          );
        })}
      </svg>
      {showTable ? (
        <div className="table-wrap"><table><caption className="sr-only">Accessible account network alternative</caption><thead><tr><th>Account</th><th>Status</th><th>Score</th><th>Pattern</th><th>Evidence</th></tr></thead><tbody>{nodes.map((node) => <tr key={node.id}><td><button className="table-link" type="button" onClick={() => onSelect?.(node)}>{node.id}</button></td><td><StatusPill value={node.status} /></td><td>{formatScore(node.score)}</td><td>{titleCase(node.pattern)}</td><td>{node.evidenceIds.join(", ")}</td></tr>)}</tbody></table></div>
      ) : null}
    </div>
  );
}
