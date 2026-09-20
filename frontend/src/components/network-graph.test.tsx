import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { NetworkGraph } from "@/components/network-graph";

const nodes = [
  { id: "account-01", score: 0.84, pattern: "shared_device", evidenceIds: ["ev-1"], status: "high_risk" as const },
  { id: "account-02", score: 0.12, pattern: "normal", evidenceIds: [], status: "normal" as const },
];
const edges = [{ source: "account-01", target: "account-02", weight: 2, sharedTypes: ["device"] }];

describe("NetworkGraph", () => {
  it("renders only server-returned graph data and supports keyboard selection", () => {
    const onSelect = vi.fn();
    render(<NetworkGraph nodes={nodes} edges={edges} onSelect={onSelect} />);

    expect(screen.getByText("2 nodes · 1 shared-identifier edges")).toBeInTheDocument();
    const riskyNode = screen.getByRole("button", { name: /account-01, high_risk, score 84%/i });
    fireEvent.keyDown(riskyNode, { key: "Enter" });
    expect(onSelect).toHaveBeenCalledWith(nodes[0]);
  });

  it("provides an accessible tabular alternative", () => {
    render(<NetworkGraph nodes={nodes} edges={edges} />);
    fireEvent.click(screen.getByRole("button", { name: /show accessible table/i }));

    expect(screen.getByRole("table", { name: /accessible account network alternative/i })).toBeInTheDocument();
    expect(screen.getByRole("cell", { name: "84%" })).toBeInTheDocument();
    expect(screen.getByText("ev-1")).toBeInTheDocument();
  });
});
