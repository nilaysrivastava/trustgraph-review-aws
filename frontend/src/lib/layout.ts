import type { GraphEdge, GraphNode } from "@/lib/schemas";

export type Point = { x: number; y: number };
export type Layout = { positions: Map<string, Point>; width: number; height: number; unlinked: number };

const WIDTH = 760;
const GAP = 34;
const MAX_RING = 24;
const GOLDEN_ANGLE = Math.PI * (3 - Math.sqrt(5));

/** Offset of member `index` from its group center: a circle for small groups, a sunflower disc with flagged accounts innermost for large ones. */
function offset(index: number, size: number, radius: number): Point {
  if (size <= MAX_RING) {
    const angle = (index / size) * Math.PI * 2 - Math.PI / 2;
    return { x: Math.cos(angle) * radius, y: Math.sin(angle) * radius };
  }
  const distance = radius * Math.sqrt((index + 0.5) / size);
  return { x: Math.cos(index * GOLDEN_ANGLE) * distance, y: Math.sin(index * GOLDEN_ANGLE) * distance };
}

/** Draw each connected group separately, flagged groups first. Accounts without links are counted, not drawn. */
export function layoutClusters(nodes: GraphNode[], edges: GraphEdge[], alwaysShow?: string): Layout {
  const neighbours = new Map(nodes.map((node) => [node.id, [] as string[]]));
  for (const edge of edges) {
    if (!neighbours.has(edge.source) || !neighbours.has(edge.target)) continue;
    neighbours.get(edge.source)!.push(edge.target);
    neighbours.get(edge.target)!.push(edge.source);
  }
  const flagged = new Set(nodes.filter((node) => node.caseId).map((node) => node.id));
  const seen = new Set<string>();
  const clusters: string[][] = [];
  let unlinked = 0;
  for (const node of nodes) {
    if (seen.has(node.id)) continue;
    const cluster: string[] = [];
    const queue = [node.id];
    seen.add(node.id);
    for (let id = queue.pop(); id !== undefined; id = queue.pop()) {
      cluster.push(id);
      for (const next of neighbours.get(id)!) if (!seen.has(next)) { seen.add(next); queue.push(next); }
    }
    if (cluster.length === 1 && !flagged.has(node.id) && node.id !== alwaysShow) unlinked += 1;
    else clusters.push(cluster.sort((a, b) => Number(flagged.has(b)) - Number(flagged.has(a)) || a.localeCompare(b)));
  }
  const risk = (cluster: string[]) => cluster.filter((id) => flagged.has(id)).length;
  clusters.sort((a, b) => risk(b) - risk(a) || b.length - a.length);

  const positions = new Map<string, Point>();
  let left = GAP;
  let top = GAP;
  let rowHeight = 0;
  let right = 0;
  for (const cluster of clusters) {
    const natural = cluster.length > MAX_RING ? 16 * Math.sqrt(cluster.length) : Math.max(30, (cluster.length * 32) / (2 * Math.PI));
    const radius = cluster.length === 1 ? 0 : Math.min(natural, (WIDTH - 2 * GAP - 40) / 2);
    const size = radius * 2 + 40;
    if (left + size > WIDTH - GAP && left > GAP) {
      left = GAP;
      top += rowHeight + GAP;
      rowHeight = 0;
    }
    cluster.forEach((id, index) => {
      const { x, y } = offset(index, cluster.length, radius);
      positions.set(id, { x: left + size / 2 + x, y: top + size / 2 + y });
    });
    right = Math.max(right, left + size);
    left += size + GAP;
    rowHeight = Math.max(rowHeight, size);
  }
  return { positions, width: Math.min(WIDTH, Math.max(380, right + GAP)), height: Math.max(220, top + rowHeight + GAP), unlinked };
}
