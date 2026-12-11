import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  Cpu,
  HelpCircle,
  Loader2,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  UserCheck,
  XCircle,
} from "lucide-react";

import type {
  CoverageDecision,
  DecisionRoute,
  EarlyExitMode,
  FraudRiskBand,
  LLMExecutionMode,
  RunSourceKind,
  RunStatus,
} from "../../api/types";

const BASE_BADGE =
  "inline-flex items-center gap-1.5 rounded-md border px-2 py-0.5 text-xs font-medium leading-5 whitespace-nowrap";

export function CoverageBadge({ value }: { value: CoverageDecision }) {
  switch (value) {
    case "covered":
      return (
        <span className={`${BASE_BADGE} border-emerald-200 bg-emerald-50 text-emerald-800`}>
          <CheckCircle2 className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
          Covered
        </span>
      );
    case "not_covered":
      return (
        <span className={`${BASE_BADGE} border-rose-200 bg-rose-50 text-rose-800`}>
          <XCircle className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
          Not covered
        </span>
      );
    case "undetermined":
      return (
        <span
          className={`${BASE_BADGE} border-amber-200 bg-amber-50 text-amber-900`}
          title="Coverage cannot be determinately established from current evidence or policy rules; distinct from Not covered."
        >
          <HelpCircle className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
          Undetermined
        </span>
      );
  }
}

export function FraudRiskBadge({ value }: { value: FraudRiskBand }) {
  switch (value) {
    case "low":
      return (
        <span className={`${BASE_BADGE} border-emerald-200 bg-emerald-50 text-emerald-800`}>
          <ShieldCheck className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
          Low risk
        </span>
      );
    case "medium":
      return (
        <span
          className={`${BASE_BADGE} border-amber-200 bg-amber-50 text-amber-900`}
          title="Moderate fraud indicator requiring review — not proof of fraud."
        >
          <AlertTriangle className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
          Medium risk
        </span>
      );
    case "high":
      return (
        <span
          className={`${BASE_BADGE} border-red-300 bg-red-50 text-red-900`}
          title="High fraud risk indicators warranting investigation — signals are never proof of fraud."
        >
          <ShieldAlert className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
          High risk (review)
        </span>
      );
    case "unknown":
      return (
        <span
          className={`${BASE_BADGE} border-slate-200 bg-slate-100 text-slate-700`}
          title="Applicable fraud checks could not be completed due to missing or ambiguous evidence."
        >
          <HelpCircle className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
          Unknown risk
        </span>
      );
  }
}

export function RouteBadge({ value }: { value: DecisionRoute }) {
  switch (value) {
    case "automatic":
      return (
        <span className={`${BASE_BADGE} border-[#0F2942]/20 bg-[#0F2942]/5 text-[#0F2942]`}>
          <CheckCircle2 className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
          Automatic
        </span>
      );
    case "human_review":
      return (
        <span className={`${BASE_BADGE} border-amber-300 bg-amber-50 text-amber-900`}>
          <UserCheck className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
          Human review
        </span>
      );
    case "fraud_review":
      return (
        <span
          className={`${BASE_BADGE} border-red-300 bg-red-50 text-red-900`}
          title="Routed to fraud review for human investigation based on material indicators."
        >
          <ShieldAlert className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
          Fraud review
        </span>
      );
  }
}

export function RunStatusBadge({ value }: { value: RunStatus }) {
  switch (value) {
    case "pending":
      return (
        <span className={`${BASE_BADGE} border-slate-200 bg-slate-50 text-slate-700`}>
          <Clock className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
          Pending
        </span>
      );
    case "running":
      return (
        <span className={`${BASE_BADGE} border-blue-200 bg-blue-50 text-blue-800`}>
          <Loader2 className="h-3.5 w-3.5 shrink-0 animate-spin" aria-hidden="true" />
          Running
        </span>
      );
    case "completed":
      return (
        <span className={`${BASE_BADGE} border-emerald-200 bg-emerald-50 text-emerald-800`}>
          <CheckCircle2 className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
          Completed
        </span>
      );
    case "failed":
      return (
        <span className={`${BASE_BADGE} border-rose-200 bg-rose-50 text-rose-800`}>
          <XCircle className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
          Failed
        </span>
      );
  }
}

export function ExecutionModeBadge({
  mode,
  model,
}: {
  mode: LLMExecutionMode;
  model?: string | null;
}) {
  if (mode === "live") {
    return (
      <span className={`${BASE_BADGE} border-indigo-200 bg-indigo-50 text-indigo-800`}>
        <Sparkles className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
        Live LLM{model ? ` · ${model}` : ""}
      </span>
    );
  }
  return (
    <span className={`${BASE_BADGE} border-slate-200 bg-slate-100 text-slate-700`}>
      <Cpu className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
      Deterministic (Offline)
    </span>
  );
}

export function EarlyExitBadge({
  mode,
  used,
}: {
  mode: EarlyExitMode;
  used?: boolean;
}) {
  if (used) {
    return (
      <span className={`${BASE_BADGE} border-blue-200 bg-blue-50 text-blue-900`}>
        Early Exit used
      </span>
    );
  }
  const label =
    mode === "shadow"
      ? "Shadow (full path)"
      : mode === "enabled"
        ? "Enabled (fallback)"
        : "Disabled";
  return (
    <span className={`${BASE_BADGE} border-slate-200 bg-slate-50 text-slate-700`}>
      {label}
    </span>
  );
}

export function SourceKindBadge({ value }: { value: RunSourceKind }) {
  switch (value) {
    case "submitted":
      return (
        <span className={`${BASE_BADGE} border-blue-200 bg-blue-50 text-blue-800`}>
          Submitted
        </span>
      );
    case "synthetic_fixture":
      return (
        <span className={`${BASE_BADGE} border-slate-200 bg-slate-100 text-slate-700`}>
          Synthetic fixture
        </span>
      );
    case "sample_fixture":
      return (
        <span className={`${BASE_BADGE} border-slate-200 bg-slate-100 text-slate-700`}>
          Sample fixture
        </span>
      );
  }
}
