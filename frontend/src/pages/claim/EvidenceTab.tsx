import { useState } from "react";
import type { Evidence, SourceType } from "../../api/types";
import { Icon } from "../../components/ui";
import { formatPct, SOURCE_ICON } from "../../lib/format";

const FILTERS: (SourceType | "all")[] = ["all", "form", "pdf", "image", "contract"];

/** The EvidenceStore: every fact the agents established, with its source. */
export function EvidenceTab({ evidences }: { evidences: Evidence[] }) {
  const [filter, setFilter] = useState<SourceType | "all">("all");
  const rows = filter === "all" ? evidences : evidences.filter((e) => e.source_type === filter);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap gap-2">
        {FILTERS.map((f) => {
          const count = f === "all" ? evidences.length : evidences.filter((e) => e.source_type === f).length;
          return (
            <button
              key={f}
              type="button"
              aria-pressed={filter === f}
              onClick={() => setFilter(f)}
              className={`rounded-full border px-3 py-1 text-sm font-semibold ${
                filter === f ? "border-primary bg-primary text-white" : "border-outline-strong text-ink hover:bg-primary-tint"
              }`}
            >
              {f === "all" ? "Toutes" : f} ({count})
            </button>
          );
        })}
      </div>
      <div className="overflow-x-auto">
        <table className="w-full text-left text-sm">
          <thead className="border-b border-outline text-xs text-muted uppercase">
            <tr>
              <th className="px-3 py-2">evidence_id</th>
              <th className="px-3 py-2">Source</th>
              <th className="px-3 py-2">Fait établi</th>
              <th className="px-3 py-2 text-right">Confiance</th>
              <th className="px-3 py-2">Référence source</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((e) => (
              <tr key={e.evidence_id} className="border-b border-outline align-top last:border-0">
                <td className="px-3 py-2 font-mono text-xs text-primary">{e.evidence_id}</td>
                <td className="px-3 py-2">
                  <span className="inline-flex items-center gap-1">
                    <Icon name={SOURCE_ICON[e.source_type]} className="!text-[16px] text-muted" />
                    {e.source_type}
                  </span>
                </td>
                <td className="px-3 py-2">{e.claim}</td>
                <td className="px-3 py-2 text-right tabular-nums">{formatPct(e.confidence)}</td>
                <td className="px-3 py-2 font-mono text-xs text-muted">{e.source_ref ?? "—"}</td>
              </tr>
            ))}
            {rows.length === 0 && (
              <tr>
                <td colSpan={5} className="px-3 py-6 text-center text-muted">Aucune preuve de ce type.</td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
