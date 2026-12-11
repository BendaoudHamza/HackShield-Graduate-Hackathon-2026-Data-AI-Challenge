"use client";

import "@xyflow/react/base.css";

import {
  Background,
  BackgroundVariant,
  Controls,
  Handle,
  MarkerType,
  Position,
  ReactFlow,
  type Edge,
  type Node,
  type NodeProps,
} from "@xyflow/react";
import clsx from "clsx";
import { useMemo, useState } from "react";
import {
  DECISION_NODE_ID,
  layoutColumns,
  type EvidenceGraph,
  type GraphEdge,
  type GraphNode,
} from "@/lib/evidence-graph";
import { pct } from "./ui";
import { FrText } from "./fr-text";

type FlowNode = Node<{ node: GraphNode; dimmed: boolean }, "evidenceNode">;
type LabelNode = Node<{ label: string }, "columnLabel">;

const COLUMN_TITLE = ["Formulaire et pièces", "Clauses du contrat", "Signaux de risque", "Décision"];
const NODE_WIDTH = 230;

const TONE_CLASS: Record<GraphNode["tone"], string> = {
  evidence: "border-evidence/50 bg-evidence-tint",
  covered: "border-covered/60 bg-covered-tint",
  alert: "border-alert/60 bg-alert-tint",
  excluded: "border-excluded/60 bg-excluded-tint",
  neutral: "border-line-strong bg-panel",
};

const EDGE_COLOR: Record<string, string> = {
  supports: "var(--color-covered)",
  contradicts: "var(--color-excluded)",
  raises_risk: "var(--color-alert)",
  cite: "var(--color-evidence)",
  signal: "var(--color-alert)",
  used: "var(--color-alert)",
  other: "var(--color-ink-faint)",
};
const edgeColor = (e: GraphEdge) => EDGE_COLOR[e.kind === "relation" ? (e.relationType ?? "other") : e.kind] ?? EDGE_COLOR.other;

function EvidenceNode({ data, selected }: NodeProps<FlowNode>) {
  const n = data.node;
  return (
    <div
      style={{ width: NODE_WIDTH }}
      className={clsx(
        "rounded-[var(--radius-panel)] border px-3 py-2 text-left shadow-[0_6px_18px_-8px_rgb(0_0_143/25%)] transition-opacity",
        TONE_CLASS[n.tone],
        n.kind === "missing" && "border-dashed",
        selected && "ring-2 ring-evidence",
        data.dimmed && "opacity-30",
      )}
    >
      <Handle type="target" position={Position.Left} className="!size-2 !border-0 !bg-ink-faint" />
      <p className={clsx("truncate text-[0.78rem] font-semibold", n.kind === "evidence" ? "font-mono text-evidence" : "text-ink")} title={n.title}>
        {n.title}
      </p>
      <p className="mt-0.5 truncate text-[0.7rem] text-ink-faint">
        {n.subtitle}
        {n.confidence != null && n.kind !== "decision" ? ` · ${pct(n.confidence)}` : ""}
      </p>
      {n.id !== DECISION_NODE_ID && <Handle type="source" position={Position.Right} className="!size-2 !border-0 !bg-ink-faint" />}
      {/* second, invisible input on the right: a link between two nodes of the same column
          (a "contradicts" between a form fact and an estimate fact) arcs through the gap on the
          right instead of leaving the frame on the left across the boxes */}
      <Handle type="target" id="in-right" position={Position.Right} className="!size-2 !border-0 !opacity-0" />
    </div>
  );
}

function ColumnLabel({ data }: NodeProps<LabelNode>) {
  return (
    <p style={{ width: NODE_WIDTH }} className="text-[0.7rem] uppercase tracking-wider text-ink-faint">
      {data.label}
    </p>
  );
}

const nodeTypes = { evidenceNode: EvidenceNode, columnLabel: ColumnLabel };

export default function EvidenceGraphView({ graph }: { graph: EvidenceGraph }) {
  const [selected, setSelected] = useState<string | null>(null);
  // evidence linked to nothing is hidden by default: with real agents a claim easily has
  // a dozen isolated facts, which shrink the useful part of the graph to nothing
  const [showUnlinked, setShowUnlinked] = useState(false);
  const connected = useMemo(() => new Set(graph.edges.flatMap((e) => [e.source, e.target])), [graph.edges]);
  const unlinked = graph.edges.length ? graph.nodes.filter((n) => !connected.has(n.id) && n.kind !== "decision") : [];
  const view: EvidenceGraph = useMemo(
    () => (showUnlinked || !graph.edges.length ? graph : { ...graph, nodes: graph.nodes.filter((n) => connected.has(n.id) || n.kind === "decision") }),
    [graph, connected, showUnlinked],
  );
  const linked = useMemo(() => {
    if (!selected) return null;
    const ids = new Set([selected]);
    for (const e of graph.edges) if (e.source === selected || e.target === selected) ids.add(e.source).add(e.target);
    return ids;
  }, [graph.edges, selected]);

  const pos = useMemo(() => layoutColumns(view), [view]);
  const columns = useMemo(() => [...new Set(view.nodes.map((n) => n.column))].sort(), [view.nodes]);

  const top = Math.min(0, ...[...pos.values()].map((p) => p.y));
  const labels: LabelNode[] = columns.map((c) => ({
    id: `label:${c}`,
    type: "columnLabel",
    position: { x: c * 300, y: top - 48 },
    data: { label: c === 2 && !view.nodes.some((n) => n.kind === "signal") ? COLUMN_TITLE[3] : (COLUMN_TITLE[c] ?? "") },
    selectable: false,
    focusable: false,
  }));
  const nodes: (FlowNode | LabelNode)[] = [...labels, ...view.nodes.map((n): FlowNode => ({
    id: n.id,
    type: "evidenceNode",
    position: pos.get(n.id) ?? { x: 0, y: 0 },
    data: { node: n, dimmed: !!linked && !linked.has(n.id) },
    selected: n.id === selected,
    ariaLabel: `${n.title}, ${n.subtitle}`,
  }))];
  const columnOf = new Map(graph.nodes.map((n) => [n.id, n.column]));
  const edges: Edge[] = graph.edges.map((e) => {
    const color = edgeColor(e);
    const sameColumn = columnOf.get(e.source) === columnOf.get(e.target);
    const active = !linked || (linked.has(e.source) && linked.has(e.target) && (e.source === selected || e.target === selected));
    return {
      id: e.id,
      source: e.source,
      target: e.target,
      targetHandle: sameColumn ? "in-right" : undefined,
      label: active && linked ? e.label : undefined,
      animated: e.kind === "cite" && active,
      style: {
        stroke: color,
        strokeWidth: active ? 1.8 : 1,
        opacity: active ? 1 : 0.15,
        strokeDasharray: e.relationType === "contradicts" || e.kind === "signal" ? "6 4" : undefined,
      },
      markerEnd: { type: MarkerType.ArrowClosed, color, width: 16, height: 16 },
      labelStyle: { fill: "var(--color-ink)", fontSize: 11 },
      labelBgStyle: { fill: "var(--color-panel)" },
    };
  });
  const current = graph.nodes.find((n) => n.id === selected);

  if (!graph.nodes.length) {
    return <p className="text-sm text-ink-soft">Aucune preuve ni décision à relier pour l&apos;instant.</p>;
  }

  return (
    <div className="space-y-4">
      {unlinked.length > 0 && (
        <div className="flex flex-wrap items-center justify-between gap-2 text-sm text-ink-soft">
          <p>
            {showUnlinked
              ? `Toutes les preuves sont affichées, dont ${unlinked.length} reliée${unlinked.length > 1 ? "s" : ""} à rien.`
              : `${unlinked.length} preuve${unlinked.length > 1 ? "s" : ""} non reliée${unlinked.length > 1 ? "s" : ""} masquée${unlinked.length > 1 ? "s" : ""} : elles restent listées dans l'EvidenceStore.`}
          </p>
          <button
            type="button"
            onClick={() => {
              setSelected(null);
              setShowUnlinked((v) => !v);
            }}
            className="rounded-md border border-line-strong px-3 py-1 text-xs text-ink hover:bg-paper"
            aria-pressed={showUnlinked}
          >
            {showUnlinked ? "Masquer les preuves non reliées" : `Afficher les ${unlinked.length} preuves non reliées`}
          </button>
        </div>
      )}
      <div
        className="h-[26rem] overflow-hidden rounded-[var(--radius-panel)] border border-line bg-night sm:h-[32rem]"
        role="figure"
        aria-label="Graphe des preuves : cliquez sur un nœud pour isoler ses liens"
      >
        <ReactFlow
          key={showUnlinked ? "all" : "linked"}
          nodes={nodes}
          edges={edges}
          nodeTypes={nodeTypes}
          fitView
          fitViewOptions={{ padding: 0.15 }}
          minZoom={0.3}
          maxZoom={1.6}
          nodesDraggable={false}
          nodesConnectable={false}
          zoomOnScroll={false}
          panOnScroll={false}
          preventScrolling={false}
          onNodeClick={(_, n) => n.type === "evidenceNode" && setSelected((s) => (s === n.id ? null : n.id))}
          onPaneClick={() => setSelected(null)}
          proOptions={{ hideAttribution: true }}
        >
          <Background variant={BackgroundVariant.Dots} gap={22} size={1} color="var(--color-line-strong)" />
          <Controls showInteractive={false} position="bottom-right" />
        </ReactFlow>
      </div>

      <ul className="flex flex-wrap gap-x-5 gap-y-1 text-xs text-ink-soft" aria-label="Légende du graphe">
        {[
          ["soutient", EDGE_COLOR.supports, false],
          ["contredit", EDGE_COLOR.contradicts, true],
          ["citée par la décision", EDGE_COLOR.cite, false],
          ["fonde un signal de risque", EDGE_COLOR.signal, true],
          ["pris en compte par la décision", EDGE_COLOR.used, false],
        ].map(([label, color, dashed]) => (
          <li key={label as string} className="flex items-center gap-2">
            <svg width="22" height="6" aria-hidden>
              <line x1="0" y1="3" x2="22" y2="3" stroke={color as string} strokeWidth="2" strokeDasharray={dashed ? "5 3" : undefined} />
            </svg>
            {label as string}
          </li>
        ))}
        <li className="flex items-center gap-2">
          <span className="inline-block h-3 w-5 rounded-sm border border-dashed border-excluded/70 bg-excluded-tint" aria-hidden />
          identifiant absent de l&apos;EvidenceStore
        </li>
      </ul>

      {current && (
        <div className="rounded-md border border-line bg-paper px-4 py-3 text-sm" role="status" aria-live="polite">
          <p className={clsx("font-semibold", current.kind === "evidence" ? "font-mono text-evidence" : "text-ink")}>{current.title}</p>
          <p className="text-xs text-ink-faint">{current.subtitle}</p>
          <p className="mt-1.5 text-ink">
            <FrText text={current.detail} quote={current.kind === "clause"} />
          </p>
          {current.sourceRef && <p className="mt-1 font-mono text-xs text-ink-faint [overflow-wrap:anywhere]">{current.sourceRef}</p>}
        </div>
      )}
    </div>
  );
}
