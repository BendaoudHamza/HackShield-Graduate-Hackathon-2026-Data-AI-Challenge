"use client";

import { useMemo, useState } from "react";
import { Background, Controls, MiniMap, Position, ReactFlow } from "@xyflow/react";
import "@xyflow/react/dist/style.css";

import { Badge } from "@/components/ui/badge";
import { formatValue } from "@/lib/evidence";
import { EDGE_KINDS, describeSelection, kindCounts, kindStyle, nodeDetails, toFlow } from "@/lib/graph";
import type { GraphEdge, InvestigationGraph } from "@/lib/types";

export function EvidenceGraph({ graph }: { graph: InvestigationGraph }) {
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const flow = useMemo(() => {
    const { nodes, edges } = toFlow(graph, selectedId);
    // The backend lays kinds out in columns, so links run left to right.
    return {
      nodes: nodes.map((n) => ({ ...n, sourcePosition: Position.Right, targetPosition: Position.Left })),
      edges,
    };
  }, [graph, selectedId]);
  const selection = describeSelection(graph, selectedId);

  return (
    <div className="space-y-4">
      <div className="space-y-2">
        <div className="h-[620px] overflow-hidden rounded-lg border bg-card">
          <ReactFlow
            // Force the light theme: the app is light-only, and React Flow would
            // otherwise follow the OS dark mode (dark canvas, unreadable nodes).
            className="light"
            nodes={flow.nodes}
            edges={flow.edges}
            // The default minimum zoom (0.5) is too large for live graphs with a long
            // evidence column, which then open cropped. Allow fitView to show everything;
            // the zoom controls bring labels back to reading size.
            minZoom={0.15}
            fitView
            fitViewOptions={{ padding: 0.04, minZoom: 0.15 }}
            nodesConnectable={false}
            nodesDraggable
            elementsSelectable
            onNodeClick={(_, n) => setSelectedId(n.id)}
            onEdgeClick={(_, e) => setSelectedId(e.id)}
            onPaneClick={() => setSelectedId(null)}
            proOptions={{ hideAttribution: true }}
          >
            <Background />
            <Controls showInteractive={false} />
            <MiniMap pannable zoomable nodeColor={(n) => kindStyle(String(n.data?.kind)).color} />
          </ReactFlow>
        </div>
        <Legend graph={graph} />
      </div>
      <aside className="min-h-24 rounded-lg border bg-card p-4 text-sm" aria-live="polite">
        {selection ? <SelectionDetails selection={selection} onSelect={setSelectedId} /> : (
          <p className="text-muted-foreground">
            Select a node or a link to see why it is part of the investigation. Each link carries its basis.
          </p>
        )}
      </aside>
    </div>
  );
}

function Legend({ graph }: { graph: InvestigationGraph }) {
  return (
    <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
      {kindCounts(graph).map(([kind, count]) => (
        <span key={kind} className="inline-flex items-center gap-1.5">
          <span className="size-2.5 rounded-sm" style={{ background: kindStyle(kind).color }} />
          {kindStyle(kind).label} ({count})
        </span>
      ))}
      {Object.entries(EDGE_KINDS).map(([kind, s]) => (
        <span key={kind} className="inline-flex items-center gap-1.5">
          <span className="h-0.5 w-4" style={{ background: s.color, opacity: s.dashed ? 0.6 : 1 }} />
          {s.label}
        </span>
      ))}
    </div>
  );
}

function EdgeLink({ edge, onSelect }: { edge: GraphEdge; onSelect: (id: string) => void }) {
  return (
    <button type="button" className="block w-full rounded border px-2 py-1 text-left hover:bg-muted" onClick={() => onSelect(edge.id)}>
      <span className="font-medium">{edge.data.kind}</span>
      <span className="block truncate text-xs text-muted-foreground">{edge.data.basis}</span>
    </button>
  );
}

function SelectionDetails({
  selection,
  onSelect,
}: {
  selection: NonNullable<ReturnType<typeof describeSelection>>;
  onSelect: (id: string) => void;
}) {
  if (selection.type === "edge") {
    const { edge, source, target } = selection;
    return (
      <div className="space-y-3">
        <Badge variant="outline">Link · {edge.data.kind}</Badge>
        <p className="text-xs text-muted-foreground">
          {source?.data.label} → {target?.data.label}
        </p>
        <div>
          <h3 className="text-xs font-semibold uppercase text-muted-foreground">Basis</h3>
          <p>{edge.data.basis}</p>
        </div>
      </div>
    );
  }

  const { node, incoming, outgoing } = selection;
  const style = kindStyle(node.data.kind);
  return (
    <div className="space-y-3">
      <span className="inline-block rounded px-2 py-0.5 text-xs font-medium" style={{ background: style.background, color: style.color }}>
        {style.label}
      </span>
      <p className="break-words font-medium">{node.data.label}</p>
      <dl className="space-y-1">
        {nodeDetails(node).map(([k, v]) => (
          <div key={k}>
            <dt className="text-xs text-muted-foreground">{k.replaceAll("_", " ")}</dt>
            <dd className="break-words">
              {k === "evidence_id" ? (
                <a className="underline" href={`#${String(v)}`}>{String(v)}</a>
              ) : (
                formatValue(v)
              )}
            </dd>
          </div>
        ))}
      </dl>
      {incoming.length + outgoing.length > 0 && (
        <div className="space-y-1">
          <h3 className="text-xs font-semibold uppercase text-muted-foreground">Links ({incoming.length + outgoing.length})</h3>
          {[...incoming, ...outgoing].map((e) => (
            <EdgeLink key={e.id} edge={e} onSelect={onSelect} />
          ))}
        </div>
      )}
    </div>
  );
}
