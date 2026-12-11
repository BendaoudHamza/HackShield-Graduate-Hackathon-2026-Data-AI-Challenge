import { BookOpen, FileSearch } from "lucide-react";
import { createContext, useContext } from "react";

import type { ClaimRunRecord } from "../../api/types";

export type ProvenanceSelection =
  | { kind: "evidence"; id: string }
  | { kind: "clause"; id: string };

export interface WorkspaceContextValue {
  run: ClaimRunRecord;
  inspectEvidence: (evidenceId: string) => void;
  inspectClause: (clauseId: string) => void;
}

export const WorkspaceContext = createContext<WorkspaceContextValue | null>(null);

export function useWorkspace(): WorkspaceContextValue {
  const ctx = useContext(WorkspaceContext);
  if (!ctx) {
    throw new Error("useWorkspace must be used inside ClaimWorkspaceLayout.");
  }
  return ctx;
}

export function EvidenceChip({
  evidenceId,
  variant = "default",
}: {
  evidenceId: string;
  variant?: "default" | "muted";
}) {
  const { inspectEvidence } = useWorkspace();
  return (
    <button
      type="button"
      onClick={() => inspectEvidence(evidenceId)}
      title={`Inspect evidence provenance: ${evidenceId}`}
      className={`font-mono-code inline-flex items-center gap-1 rounded border px-1.5 py-0.5 text-[11px] font-medium transition-colors ${
        variant === "muted"
          ? "border-slate-200 bg-slate-50 text-slate-600 hover:border-slate-300 hover:bg-slate-100"
          : "border-blue-200 bg-[#EFF6FF] text-[#1D4ED8] hover:border-blue-300 hover:bg-blue-100"
      }`}
    >
      <FileSearch className="h-3 w-3 shrink-0" aria-hidden="true" />
      {evidenceId}
    </button>
  );
}

export function ClauseChip({ clauseId }: { clauseId: string }) {
  const { inspectClause } = useWorkspace();
  return (
    <button
      type="button"
      onClick={() => inspectClause(clauseId)}
      title={`Inspect verbatim policy clause: ${clauseId}`}
      className="font-mono-code inline-flex items-center gap-1 rounded border border-[#0F2942]/25 bg-[#0F2942]/5 px-1.5 py-0.5 text-[11px] font-medium text-[#0F2942] transition-colors hover:border-[#0F2942]/50 hover:bg-[#0F2942]/10"
    >
      <BookOpen className="h-3 w-3 shrink-0" aria-hidden="true" />
      {clauseId}
    </button>
  );
}
