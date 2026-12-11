"use client";

import clsx from "clsx";
import type { EvidenceGraph } from "@/lib/evidence-graph";
import { FrText } from "./fr-text";

/** Text version of the graph: every link, readable without the canvas (mobile, screen readers, print). */
export function EvidenceLinks({ graph }: { graph: EvidenceGraph }) {
  const title = new Map(graph.nodes.map((n) => [n.id, n]));
  if (!graph.edges.length) return <p className="text-sm text-ink-soft">Aucun lien enregistré entre les preuves.</p>;
  return (
    <div className="relative overflow-x-auto">
      <table className="w-full min-w-[34rem] text-sm">
        <caption className="sr-only">Liens entre preuves, clauses, signaux et décision</caption>
        <thead>
          <tr className="border-b border-line text-left text-ink-faint">
            <th className="pb-2 font-normal">De</th>
            <th className="pb-2 font-normal">Lien</th>
            <th className="pb-2 font-normal">Vers</th>
            <th className="pb-2 font-normal">Source du lien</th>
          </tr>
        </thead>
        <tbody>
          {graph.edges.map((e) => {
            const from = title.get(e.source);
            const to = title.get(e.target);
            return (
              <tr key={e.id} className="border-b border-line align-top last:border-0">
                <td className={clsx("py-2 pr-3 font-mono text-xs", from?.kind === "missing" ? "text-excluded" : "text-evidence")}>{from?.title}</td>
                <td className="py-2 pr-3 text-ink">
                  {e.label}
                  {e.explanation && (
                    <span className="block text-xs text-ink-faint">
                      <FrText text={e.explanation} />
                    </span>
                  )}
                </td>
                <td className={clsx("py-2 pr-3 text-xs", to?.kind === "missing" ? "text-excluded" : "text-ink")}>{to?.title}</td>
                <td className="py-2 text-xs text-ink-faint">
                  {e.kind === "relation" ? "relations" : e.kind === "signal" ? "signaux de fraude" : "décision"}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
