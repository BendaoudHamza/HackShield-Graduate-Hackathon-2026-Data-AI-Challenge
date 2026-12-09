// Pure helpers that turn the backend investigation graph into styled React Flow
// elements. No React here, so the mapping is unit-tested in graph.test.ts.
import type { GraphEdge, GraphNode, InvestigationGraph, JsonValue } from "./types";

export interface KindStyle {
  label: string;
  color: string; // border and minimap colour
  background: string;
}

export const NODE_KINDS: Record<string, KindStyle> = {
  claim: { label: "Claim", color: "#2563eb", background: "#eff6ff" },
  evidence: { label: "Evidence", color: "#0d9488", background: "#f0fdfa" },
  document: { label: "Source file", color: "#64748b", background: "#f8fafc" },
  vehicle_identifier: { label: "Vehicle identifier", color: "#7c3aed", background: "#f5f3ff" },
  fraud_indicator: { label: "Risk indicator", color: "#dc2626", background: "#fef2f2" },
  historical_claim: { label: "Earlier claim", color: "#d97706", background: "#fffbeb" },
  policy_clause: { label: "Policy clause", color: "#16a34a", background: "#f0fdf4" },
};

const FALLBACK: KindStyle = { label: "Other", color: "#6b7280", background: "#ffffff" };

export function kindStyle(kind: string): KindStyle {
  return NODE_KINDS[kind] ?? FALLBACK;
}

export const EDGE_KINDS: Record<string, { label: string; color: string; dashed: boolean; animated: boolean }> = {
  references: { label: "References", color: "#94a3b8", dashed: false, animated: false },
  supports: { label: "Supports indicator", color: "#dc2626", dashed: true, animated: false },
  matches: { label: "Matches", color: "#7c3aed", dashed: false, animated: false },
  potential_duplicate: { label: "Potential duplicate", color: "#dc2626", dashed: false, animated: true },
};

export function edgeStyle(kind: string) {
  return EDGE_KINDS[kind] ?? { label: kind, color: "#94a3b8", dashed: true, animated: false };
}

export interface FlowNode {
  id: string;
  position: { x: number; y: number };
  data: { label: string; kind: string };
  style: Record<string, string | number>;
}

export interface FlowEdge {
  id: string;
  source: string;
  target: string;
  label?: string;
  animated: boolean;
  data: { kind: string; basis: string };
  style: Record<string, string | number>;
  labelStyle: Record<string, string | number>;
  labelBgStyle: Record<string, string | number>;
}

const MAX_LABEL = 60;
// The backend spaces columns 280 px apart for 200 px nodes. Tightening the
// horizontal gap lets fitView zoom in further, so labels stay readable. The
// column order and vertical layout are unchanged.
export const X_SCALE = 0.82;

export function shortLabel(label: string): string {
  return label.length > MAX_LABEL ? label.slice(0, MAX_LABEL - 1) + "…" : label;
}

export function toFlow(graph: InvestigationGraph, selectedId: string | null = null) {
  const connected = new Set<string>();
  if (selectedId) {
    for (const e of graph.edges) {
      if (e.source === selectedId || e.target === selectedId) connected.add(e.id);
    }
  }

  const nodes: FlowNode[] = graph.nodes.map((n) => {
    const s = kindStyle(n.data.kind);
    const selected = n.id === selectedId;
    return {
      id: n.id,
      position: { x: Math.round(n.position.x * X_SCALE), y: n.position.y },
      data: { label: shortLabel(n.data.label), kind: n.data.kind },
      style: {
        border: `${selected ? 3 : 1.5}px solid ${s.color}`,
        background: s.background,
        color: "#0f172a", // explicit: never inherit a light text colour from a dark theme
        borderRadius: 8,
        fontSize: 13,
        lineHeight: 1.25,
        width: 210,
      },
    };
  });

  const edges: FlowEdge[] = graph.edges.map((e) => {
    const s = edgeStyle(e.data.kind);
    const dim = selectedId !== null && !connected.has(e.id) && e.id !== selectedId;
    return {
      id: e.id,
      source: e.source,
      target: e.target,
      // Only rare, decisive links get a text label; the legend explains the rest.
      label: e.data.kind === "matches" || e.data.kind === "potential_duplicate" ? s.label : undefined,
      animated: s.animated,
      data: e.data,
      labelStyle: { fill: "#0f172a", fontSize: 10 },
      labelBgStyle: { fill: "#ffffff", fillOpacity: 0.9 },
      style: {
        stroke: s.color,
        strokeWidth: e.id === selectedId || connected.has(e.id) ? 2.5 : 1.5,
        strokeDasharray: s.dashed ? "5 4" : "none",
        opacity: dim ? 0.25 : 1,
      },
    };
  });
  return { nodes, edges };
}

export type Selection =
  | { type: "node"; node: GraphNode; incoming: GraphEdge[]; outgoing: GraphEdge[] }
  | { type: "edge"; edge: GraphEdge; source?: GraphNode; target?: GraphNode };

export function describeSelection(graph: InvestigationGraph, id: string | null): Selection | null {
  if (!id) return null;
  const node = graph.nodes.find((n) => n.id === id);
  if (node) {
    return {
      type: "node",
      node,
      incoming: graph.edges.filter((e) => e.target === id),
      outgoing: graph.edges.filter((e) => e.source === id),
    };
  }
  const edge = graph.edges.find((e) => e.id === id);
  if (!edge) return null;
  return {
    type: "edge",
    edge,
    source: graph.nodes.find((n) => n.id === edge.source),
    target: graph.nodes.find((n) => n.id === edge.target),
  };
}

// Node data entries worth showing, excluding the ones already rendered as title.
export function nodeDetails(node: GraphNode): [string, JsonValue][] {
  return Object.entries(node.data)
    .filter(([k, v]) => k !== "kind" && k !== "label" && v !== undefined)
    .map(([k, v]) => [k, v as JsonValue]);
}

export function kindCounts(graph: InvestigationGraph): [string, number][] {
  const counts = new Map<string, number>();
  for (const n of graph.nodes) counts.set(n.data.kind, (counts.get(n.data.kind) ?? 0) + 1);
  return [...counts.entries()];
}
