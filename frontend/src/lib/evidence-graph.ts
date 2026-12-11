import type { DecisionResult, Evidence, EvidenceRelation, EvidenceStore, FraudSignal } from "@/lib/api/client";

/**
 * Builds the evidence graph of a claim from API data only. Every edge comes
 * from a field returned by the backend:
 *   - relation : GET /claims/{id}/relations (EvidenceRelation)
 *   - cite     : DecisionResult.citations and assertions (evidence or clause cited by the decision)
 *   - signal   : FraudSignal.evidence_ids (evidence a fraud signal relies on)
 *   - used     : DecisionResult.fraud_signals (signal codes the decision took into account)
 * A cited identifier that the EvidenceStore does not contain becomes a "missing"
 * node instead of being dropped: an invented citation must stay visible.
 */

export type GraphNodeKind = "evidence" | "clause" | "signal" | "decision" | "missing";
export type GraphEdgeKind = "relation" | "cite" | "signal" | "used";

export interface GraphNode {
  id: string;
  kind: GraphNodeKind;
  column: number;
  title: string;
  subtitle: string;
  detail: string;
  sourceType?: string;
  sourceRef?: string | null;
  confidence?: number;
  tone: "evidence" | "covered" | "alert" | "excluded" | "neutral";
}

export interface GraphEdge {
  id: string;
  source: string;
  target: string;
  kind: GraphEdgeKind;
  relationType?: EvidenceRelation["relation_type"];
  label: string;
  explanation?: string;
}

export interface EvidenceGraph {
  nodes: GraphNode[];
  edges: GraphEdge[];
  missing: string[];
}

export const RELATION_LABEL: Record<EvidenceRelation["relation_type"], string> = {
  supports: "soutient",
  contradicts: "contredit",
  derived_from: "dérivée de",
  applies_to: "s'applique à",
  raises_risk: "signale un risque",
  referenced_by: "référencée par",
};

export const EDGE_LABEL: Record<Exclude<GraphEdgeKind, "relation">, string> = {
  cite: "citée par la décision",
  signal: "fonde le signal",
  used: "pris en compte",
};

const DECISION_LABEL: Record<DecisionResult["decision"], string> = {
  covered: "Couvert",
  not_covered: "Non couvert",
  undetermined: "Non déterminé",
};
const ROUTE_LABEL: Record<DecisionResult["route"], string> = {
  automatic: "décision automatique",
  human_review: "revue humaine",
  fraud_review: "revue fraude",
};
const RISK_TONE: Record<string, GraphNode["tone"]> = { high: "excluded", medium: "alert", low: "neutral" };
const RISK_LABEL: Record<string, string> = { high: "risque élevé", medium: "risque moyen", low: "risque faible" };
/** French labels for known signal codes; an unknown code is shown as is. */
export const SIGNAL_LABEL: Record<string, string> = {
  estimate_before_incident: "Devis antérieur au sinistre",
  material_amount_mismatch: "Écart important de montant",
};

export const DECISION_NODE_ID = "decision";
const SOURCE_FR: Record<string, string> = { form: "formulaire", pdf: "document", image: "image", audio: "déclaration vocale" };
const clauseIdOf = (e: Evidence) => {
  const attrs = (e.attributes ?? {}) as Record<string, unknown>;
  return typeof attrs.clause_id === "string" ? attrs.clause_id : null;
};

export function buildEvidenceGraph(input: {
  store?: EvidenceStore | null;
  relations?: EvidenceRelation[] | null;
  decision?: DecisionResult | null;
  signals?: FraudSignal[] | null;
}): EvidenceGraph {
  const evidences = input.store?.evidences ?? [];
  const signals = input.signals ?? [];
  const decision = input.decision ?? null;
  const nodes = new Map<string, GraphNode>();
  const edges = new Map<string, GraphEdge>();
  const missing = new Set<string>();

  // index: evidence ids, plus clause ids ("C-01") pointing to their contract evidence
  const resolveIndex = new Map<string, string>();
  for (const e of evidences) {
    const isClause = e.source_type === "contract";
    nodes.set(e.evidence_id, {
      id: e.evidence_id,
      kind: isClause ? "clause" : "evidence",
      column: isClause ? 1 : 0,
      title: isClause && clauseIdOf(e) ? `Clause ${clauseIdOf(e)}` : e.evidence_id,
      subtitle: isClause ? e.evidence_id : SOURCE_FR[e.source_type] ?? e.source_type,
      detail: e.claim,
      sourceType: e.source_type,
      sourceRef: e.source_ref,
      confidence: e.confidence,
      tone: isClause ? "neutral" : "evidence",
    });
    resolveIndex.set(e.evidence_id, e.evidence_id);
    const clause = clauseIdOf(e);
    if (clause) resolveIndex.set(clause, e.evidence_id);
  }

  const resolve = (ref: string): string => {
    const hit = resolveIndex.get(ref) ?? resolveIndex.get(`ev-contract-${ref.toLowerCase()}`);
    if (hit) return hit;
    const id = `missing:${ref}`;
    if (!nodes.has(id)) {
      missing.add(ref);
      nodes.set(id, {
        id,
        kind: "missing",
        column: /^C-\d+$/i.test(ref) ? 1 : 0,
        title: ref,
        subtitle: "absente de l'EvidenceStore",
        detail: "Identifiant cité, mais aucune preuve de l'EvidenceStore ne lui correspond.",
        tone: "excluded",
      });
    }
    return id;
  };
  const addEdge = (e: GraphEdge) => {
    if (e.source !== e.target && !edges.has(e.id)) edges.set(e.id, e);
  };

  for (const s of signals) {
    const id = `signal:${s.signal_id}`;
    nodes.set(id, {
      id,
      kind: "signal",
      column: 2,
      title: SIGNAL_LABEL[s.code] ?? s.code,
      subtitle: `${s.code} · ${RISK_LABEL[s.risk_level] ?? s.risk_level} · contribution ${Math.round(s.contribution * 100)} %`,
      detail: s.explanation,
      tone: RISK_TONE[s.risk_level] ?? "alert",
    });
    for (const ref of s.evidence_ids ?? []) {
      const from = resolve(ref);
      addEdge({ id: `signal:${from}->${id}`, source: from, target: id, kind: "signal", label: EDGE_LABEL.signal });
    }
  }

  if (decision) {
    const d = DECISION_LABEL[decision.decision];
    nodes.set(DECISION_NODE_ID, {
      id: DECISION_NODE_ID,
      kind: "decision",
      column: 3,
      title: `Décision : ${d}`,
      subtitle: ROUTE_LABEL[decision.route],
      detail: decision.explanation,
      confidence: decision.confidence,
      tone: decision.decision === "covered" ? "covered" : decision.decision === "not_covered" ? "excluded" : "alert",
    });
    const cited = new Set<string>(decision.citations ?? []);
    for (const a of decision.assertions ?? []) [...(a.evidence_ids ?? []), ...(a.clause_ids ?? [])].forEach((c) => cited.add(c));
    for (const ref of cited) {
      const from = resolve(ref);
      addEdge({ id: `cite:${from}`, source: from, target: DECISION_NODE_ID, kind: "cite", label: EDGE_LABEL.cite });
    }
    const used = new Set(decision.fraud_signals ?? []);
    for (const s of signals) {
      if (used.has(s.code)) {
        addEdge({ id: `used:${s.signal_id}`, source: `signal:${s.signal_id}`, target: DECISION_NODE_ID, kind: "used", label: EDGE_LABEL.used });
      }
    }
  }

  // The API returns the relations of every run of the claim: a reprocessed claim
  // repeats the same link under a new relation_id. Show each link once.
  const seenRelations = new Set<string>();
  for (const r of input.relations ?? []) {
    const from = resolve(r.source_id);
    const to = resolve(r.target_id);
    const key = `${from}|${r.relation_type}|${to}`;
    if (seenRelations.has(key)) continue;
    seenRelations.add(key);
    addEdge({
      id: `relation:${r.relation_id}`,
      source: from,
      target: to,
      kind: "relation",
      relationType: r.relation_type,
      label: RELATION_LABEL[r.relation_type],
      explanation: r.explanation,
    });
  }

  // without fraud signals, the decision moves next to the clauses
  if (!signals.length) {
    const dn = nodes.get(DECISION_NODE_ID);
    if (dn) dn.column = 2;
  }
  return { nodes: [...nodes.values()], edges: [...edges.values()], missing: [...missing] };
}

/** Deterministic column layout: no physics, the same data always gives the same picture. */
export function layoutColumns(graph: EvidenceGraph, opts = { colWidth: 300, rowHeight: 96 }) {
  const byCol = new Map<number, GraphNode[]>();
  for (const n of graph.nodes) (byCol.get(n.column) ?? byCol.set(n.column, []).get(n.column)!).push(n);
  const tallest = Math.max(1, ...[...byCol.values()].map((c) => c.length));
  const pos = new Map<string, { x: number; y: number }>();
  for (const [col, list] of byCol) {
    list.sort((a, b) => (a.sourceType ?? a.kind).localeCompare(b.sourceType ?? b.kind) || a.id.localeCompare(b.id));
    const offset = ((tallest - list.length) * opts.rowHeight) / 2;
    list.forEach((n, i) => pos.set(n.id, { x: col * opts.colWidth, y: offset + i * opts.rowHeight }));
  }
  return pos;
}
