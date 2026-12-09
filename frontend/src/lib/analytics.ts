// Pure helpers for the analytics dashboard (docs/PHASE6.md). No I/O, unit-tested.
import type { Analytics, ModelUsage } from "./types";

export interface Bar {
  key: string;
  label: string;
  value: number;
  share: number; // 0..1 of the largest bar, for the bar length
}

const LABELS: Record<string, string> = {
  covered: "Covered",
  not_covered: "Not covered",
  undetermined: "Undetermined",
  automatic: "Automatic",
  human_review: "Human review",
  fraud_review: "Fraud review",
  low: "Low",
  elevated: "Elevated",
  high: "High",
  unassessed: "Unassessed",
  normal: "Normal",
  pdf: "PDF",
};

export function labelOf(key: string): string {
  return LABELS[key] ?? key.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());
}

// Known categories keep a fixed order so a bar never moves when a count changes;
// unknown keys follow in alphabetical order.
const ORDER = [
  "covered", "not_covered", "undetermined",
  "automatic", "human_review", "fraud_review",
  "low", "elevated", "high", "unassessed",
  "normal",
];

export function toBars(counts: Record<string, number | null>, order: "fixed" | "key" = "fixed"): Bar[] {
  const entries = Object.entries(counts).filter((e): e is [string, number] => typeof e[1] === "number");
  const rank = (k: string) => {
    const i = ORDER.indexOf(k);
    return i === -1 ? ORDER.length : i;
  };
  entries.sort(([a], [b]) => (order === "fixed" ? rank(a) - rank(b) : 0) || a.localeCompare(b));
  const max = Math.max(0, ...entries.map(([, v]) => v));
  return entries.map(([key, value]) => ({ key, label: labelOf(key), value, share: max > 0 ? value / max : 0 }));
}

export interface UsageRow extends ModelUsage {
  scope: string;
  model: string;
  operation: string;
}

// model_usage is scope (agent or API route) -> model -> operation. Flatten it for a table,
// busiest first.
export function usageRows(usage: Analytics["model_usage"]): UsageRow[] {
  const rows: UsageRow[] = [];
  for (const [scope, models] of Object.entries(usage)) {
    for (const [model, operations] of Object.entries(models)) {
      for (const [operation, u] of Object.entries(operations)) rows.push({ scope, model, operation, ...u });
    }
  }
  return rows.sort((a, b) => b.invocations - a.invocations || a.scope.localeCompare(b.scope));
}

export function formatMs(ms: number | null | undefined): string {
  if (ms === null || ms === undefined || !Number.isFinite(ms)) return "—";
  return ms >= 1000 ? `${(ms / 1000).toFixed(2)} s` : `${Math.round(ms)} ms`;
}

export function formatPercent(rate: number | null | undefined): string {
  if (rate === null || rate === undefined || !Number.isFinite(rate)) return "—";
  return `${Math.round(rate * 100)}%`;
}

// A null total is unknown (unpriced or incomplete accounting), not zero.
export function formatUsd(amount: string | null): string {
  if (amount === null) return "Unknown";
  const n = Number(amount);
  if (!Number.isFinite(n)) return "Unknown";
  return n === 0 ? "$0" : n < 0.01 ? `$${n.toFixed(6)}` : `$${n.toFixed(2)}`;
}

export function openReviews(workload: Record<string, number>): number {
  return Object.values(workload).reduce((sum, n) => sum + n, 0);
}

export function sumTokens(rows: UsageRow[]): { input: number; output: number } {
  return rows.reduce(
    (t, r) => ({ input: t.input + r.input_tokens_reported, output: t.output + r.output_tokens_reported }),
    { input: 0, output: 0 },
  );
}

// Cost of one usage row. A row whose attempts are all unpriced has an unknown cost,
// not a zero one; a partly priced row shows the known part and the unpriced count.
export function usageCost(row: { estimated_known_usd: string; unpriced_calls: number; invocations: number }): string {
  if (row.unpriced_calls > 0 && row.unpriced_calls >= row.invocations) return "Unknown";
  const known = formatUsd(row.estimated_known_usd);
  return row.unpriced_calls > 0 ? `${known} + ${row.unpriced_calls} unpriced` : known;
}

export function plural(count: number, one: string, many = `${one}s`): string {
  return `${count.toLocaleString("en-GB")} ${count === 1 ? one : many}`;
}
