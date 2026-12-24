import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { NetworkGraph } from "@/components/network-graph";
import { layoutClusters } from "@/lib/layout";

const nodes = [
  { id: "account-001", score: 0.84, status: "high_risk" as const, caseId: "case-1" },
  { id: "account-002", score: 0.12, status: "normal" as const, caseId: null },
  { id: "account-003", score: 0.001, status: "normal" as const, caseId: null },
];
const edges = [{ source: "account-001", target: "account-002", weight: 2, sharedTypes: ["device"] }];

describe("NetworkGraph", () => {
  it("supports keyboard selection", () => {
    const onSelect = vi.fn();
    render(<NetworkGraph nodes={nodes} edges={edges} onSelect={onSelect} />);
    fireEvent.keyDown(screen.getByRole("button", { name: /account-001, high risk, score 84%/i }), { key: "Enter" });
    expect(onSelect).toHaveBeenCalledWith(nodes[0]);
  });

  it("says which accounts are not drawn and lists them in the table", () => {
    render(<NetworkGraph nodes={nodes} edges={edges} linksOmitted={7} />);
    expect(screen.getByText(/1 accounts without links are listed in the table only · 7 weaker links not shown/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /account-003/ })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /show accessible table/i }));
    expect(screen.getByRole("button", { name: "account-003" })).toBeInTheDocument();
    expect(screen.getByRole("cell", { name: "<1%" })).toBeInTheDocument();
  });
});

describe("layoutClusters", () => {
  it.each([5, 100, 400])("keeps groups of %i inside the canvas without overlaps", (groupSize) => {
    const many = Array.from({ length: 400 }, (_, index) => ({ id: `n${index}`, score: 0, status: "normal" as const, caseId: index < 5 ? "c" : null }));
    const links = many.filter((_, index) => index % groupSize).map((node) => ({ source: `n${Number(node.id.slice(1)) - 1}`, target: node.id, weight: 1, sharedTypes: ["ip"] }));
    const { positions, width, height } = layoutClusters(many, links);
    const points = [...positions.values()];
    expect(points).toHaveLength(400);
    for (const [index, point] of points.entries()) {
      expect(point.x > 0 && point.x < width && point.y > 0 && point.y < height).toBe(true);
      for (const other of points.slice(index + 1)) expect(Math.hypot(point.x - other.x, point.y - other.y)).toBeGreaterThan(20);
    }
  });
});
