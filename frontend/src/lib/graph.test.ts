import { readFileSync } from "node:fs";
import path from "node:path";

import { describe, expect, it } from "vitest";

import { X_SCALE, describeSelection, kindCounts, kindStyle, nodeDetails, shortLabel, toFlow } from "./graph";
import type { InvestigationGraph } from "./types";

const ROOT = path.resolve(__dirname, "../../..");
const graph = JSON.parse(
  readFileSync(path.join(ROOT, "fixtures/fraud/example-graph.json"), "utf-8"),
) as InvestigationGraph;

describe("toFlow on the shared Phase 3 fixture", () => {
  const flow = toFlow(graph);

  it("keeps every node, edge and backend position", () => {
    expect(flow.nodes).toHaveLength(graph.nodes.length);
    expect(flow.edges).toHaveLength(graph.edges.length);
    // Column order and rows are preserved; only the horizontal gap is tightened.
    flow.nodes.forEach((n, i) => {
      expect(n.position.y).toBe(graph.nodes[i].position.y);
      expect(n.position.x).toBe(Math.round(graph.nodes[i].position.x * X_SCALE));
    });
  });

  it("styles the potential duplicate edge as animated red", () => {
    const dup = flow.edges.find((e) => e.data.kind === "potential_duplicate")!;
    expect(dup.animated).toBe(true);
    expect(dup.style.stroke).toBe("#dc2626");
    expect(dup.label).toBe("Potential duplicate");
  });

  it("sets explicit dark text so nodes stay readable under a dark OS theme", () => {
    expect(flow.nodes.every((n) => n.style.color === "#0f172a")).toBe(true);
    expect(flow.edges.every((e) => e.labelStyle.fill === "#0f172a")).toBe(true);
  });

  it("labels only matches and potential duplicates", () => {
    const labelled = new Set(flow.edges.filter((e) => e.label).map((e) => e.data.kind));
    expect(labelled).toEqual(new Set(["matches", "potential_duplicate"]));
  });

  it("dims edges unrelated to the selection", () => {
    const indicator = graph.nodes.find((n) => n.data.kind === "fraud_indicator")!;
    const selected = toFlow(graph, indicator.id);
    const related = selected.edges.filter((e) => e.source === indicator.id || e.target === indicator.id);
    expect(related.length).toBeGreaterThan(0);
    expect(related.every((e) => e.style.opacity === 1)).toBe(true);
    expect(selected.edges.some((e) => e.style.opacity === 0.25)).toBe(true);
  });
});

describe("selection details", () => {
  it("describes an indicator node with its supporting edges", () => {
    const indicator = graph.nodes.find((n) => n.data.kind === "fraud_indicator")!;
    const sel = describeSelection(graph, indicator.id);
    expect(sel?.type).toBe("node");
    if (sel?.type === "node") {
      expect(sel.incoming.every((e) => e.target === indicator.id)).toBe(true);
      expect(sel.incoming.some((e) => e.data.kind === "supports")).toBe(true);
      expect(nodeDetails(sel.node).map(([k]) => k)).toContain("recommended_action");
    }
  });

  it("describes an edge with its basis and endpoints", () => {
    const edge = graph.edges.find((e) => e.data.kind === "matches")!;
    const sel = describeSelection(graph, edge.id);
    expect(sel?.type).toBe("edge");
    if (sel?.type === "edge") {
      expect(sel.edge.data.basis).toMatch(/^Matching normalized/);
      expect(sel.source?.id).toBe(edge.source);
    }
  });

  it("returns null for unknown or empty selections", () => {
    expect(describeSelection(graph, "nope")).toBeNull();
    expect(describeSelection(graph, null)).toBeNull();
  });
});

describe("helpers", () => {
  it("counts node kinds", () => {
    expect(Object.fromEntries(kindCounts(graph))).toMatchObject({ claim: 1, fraud_indicator: 1, historical_claim: 1 });
  });

  it("falls back for unknown kinds and shortens long labels", () => {
    expect(kindStyle("mystery").label).toBe("Other");
    expect(shortLabel("x".repeat(80))).toHaveLength(60);
  });
});
