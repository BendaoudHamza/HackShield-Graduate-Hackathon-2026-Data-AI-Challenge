/** Small presentational components of the VeriClaim AXA design system. */

import type { ReactNode } from "react";
import type { CoverageDecision, ErrorState, FraudRisk, Route } from "../api/types";
import { DECISION_LABEL, ERROR_STATE_HELP, RISK_LABEL, ROUTE_LABEL } from "../lib/format";

export function Icon({ name, className = "" }: { name: string; className?: string }) {
  return (
    <span aria-hidden="true" className={`material-symbols-outlined text-[20px] ${className}`}>
      {name}
    </span>
  );
}

export function Card({ title, actions, children, className = "" }: {
  title?: ReactNode;
  actions?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section className={`rounded-md border border-outline bg-surface ${className}`}>
      {title !== undefined && (
        <header className="flex items-center justify-between gap-4 border-b border-outline px-6 py-4">
          <h2 className="text-base font-semibold text-ink">{title}</h2>
          {actions}
        </header>
      )}
      <div className="p-6">{children}</div>
    </section>
  );
}

type Tone = "success" | "warning" | "danger" | "info" | "neutral";

const TONE: Record<Tone, string> = {
  success: "bg-success-tint text-on-success-tint",
  warning: "bg-warning-tint text-on-warning-tint",
  danger: "bg-danger-tint text-on-danger-tint",
  info: "bg-info-tint text-primary",
  neutral: "bg-neutral-tint text-on-neutral-tint",
};

export function Badge({ tone, icon, children, title }: {
  tone: Tone;
  icon?: string;
  children: ReactNode;
  title?: string;
}) {
  return (
    <span
      title={title}
      className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-semibold whitespace-nowrap ${TONE[tone]}`}
    >
      {icon && <Icon name={icon} className="!text-[16px]" />}
      {children}
    </span>
  );
}

const DECISION_TONE: Record<CoverageDecision, Tone> = { covered: "success", not_covered: "neutral", undetermined: "warning" };
const DECISION_ICON: Record<CoverageDecision, string> = { covered: "check_circle", not_covered: "cancel", undetermined: "help" };

export function DecisionBadge({ decision }: { decision: CoverageDecision | null }) {
  if (!decision) return <Badge tone="danger" icon="error">Rejeté</Badge>;
  return <Badge tone={DECISION_TONE[decision]} icon={DECISION_ICON[decision]}>{DECISION_LABEL[decision]}</Badge>;
}

const ROUTE_TONE: Record<Route, Tone> = { automatic: "info", human_review: "warning", fraud_review: "danger" };
const ROUTE_ICON: Record<Route, string> = { automatic: "bolt", human_review: "person", fraud_review: "policy" };

export function RouteBadge({ route }: { route: Route }) {
  return <Badge tone={ROUTE_TONE[route]} icon={ROUTE_ICON[route]}>{ROUTE_LABEL[route]}</Badge>;
}

const RISK_DOT: Record<FraudRisk, string> = { low: "bg-success", medium: "bg-warning", high: "bg-axa-red", unknown: "bg-outline-strong" };

export function RiskDot({ risk, score }: { risk: FraudRisk | null; score?: number | null }) {
  const value = risk ?? "unknown";
  return (
    <span className="inline-flex items-center gap-2 whitespace-nowrap">
      <span className={`h-2.5 w-2.5 rounded-full ${RISK_DOT[value]}`} />
      {RISK_LABEL[value]}
      {score !== undefined && score !== null && <span className="font-mono text-xs text-muted">{score.toFixed(2)}</span>}
    </span>
  );
}

export function ErrorChip({ state }: { state: ErrorState | string }) {
  const help = ERROR_STATE_HELP[state as ErrorState] ?? state;
  return (
    <span title={help} className="inline-flex rounded-sm bg-danger-tint px-1.5 py-0.5 font-mono text-xs text-on-danger-tint">
      {state}
    </span>
  );
}

export function EvidenceChip({ id, active, onHover }: {
  id: string;
  active?: boolean;
  onHover?: (id: string | null) => void;
}) {
  return (
    <button
      type="button"
      onMouseEnter={() => onHover?.(id)}
      onMouseLeave={() => onHover?.(null)}
      onFocus={() => onHover?.(id)}
      onBlur={() => onHover?.(null)}
      className={`rounded-sm border px-1.5 py-0.5 font-mono text-xs transition-colors ${
        active ? "border-primary bg-primary text-white" : "border-primary-container bg-primary-tint text-primary"
      }`}
    >
      {id}
    </button>
  );
}

export function ClauseChip({ id }: { id: string }) {
  return (
    <span className="inline-flex items-center gap-1 rounded-sm border border-outline-strong bg-surface px-1.5 py-0.5 font-mono text-xs text-ink">
      <Icon name="gavel" className="!text-[14px]" />
      {id}
    </span>
  );
}

const BANNER_TONE: Record<Tone, string> = {
  success: "border-success bg-success-tint text-on-success-tint",
  warning: "border-warning bg-warning-tint text-on-warning-tint",
  danger: "border-axa-red bg-danger-tint text-on-danger-tint",
  info: "border-primary bg-info-tint text-primary",
  neutral: "border-outline-strong bg-neutral-tint text-on-neutral-tint",
};

export function Banner({ tone, icon, title, children }: {
  tone: Tone;
  icon: string;
  title: ReactNode;
  children?: ReactNode;
}) {
  return (
    <div role="status" className={`flex gap-3 rounded-md border-l-4 px-4 py-3 ${BANNER_TONE[tone]}`}>
      <Icon name={icon} />
      <div>
        <p className="font-semibold">{title}</p>
        {children && <div className="mt-1 text-sm">{children}</div>}
      </div>
    </div>
  );
}

export function Loading({ label = "Chargement…" }: { label?: string }) {
  return (
    <div className="flex items-center gap-2 py-6 text-muted" role="status">
      <Icon name="progress_activity" className="animate-spin" />
      {label}
    </div>
  );
}

export function ErrorBox({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <Banner tone="danger" icon="error" title="Impossible de charger les données">
      <p>{message}</p>
      {onRetry && (
        <button type="button" onClick={onRetry} className="mt-2 font-semibold underline">
          Réessayer
        </button>
      )}
    </Banner>
  );
}

export function Button({ children, variant = "primary", icon, ...props }: React.ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "primary" | "secondary";
  icon?: string;
}) {
  const style =
    variant === "primary"
      ? "bg-primary text-white hover:bg-blue-600 disabled:bg-outline-strong"
      : "border border-primary text-primary bg-surface hover:bg-primary-tint disabled:text-muted disabled:border-outline";
  return (
    <button
      type="button"
      {...props}
      className={`inline-flex items-center justify-center gap-2 rounded px-4 py-2 text-sm font-semibold transition-colors disabled:cursor-not-allowed ${style} ${props.className ?? ""}`}
    >
      {icon && <Icon name={icon} className="!text-[18px]" />}
      {children}
    </button>
  );
}

export function Tabs<T extends string>({ tabs, active, onChange }: {
  tabs: { id: T; label: string; icon: string; count?: number }[];
  active: T;
  onChange: (id: T) => void;
}) {
  return (
    <div role="tablist" className="flex gap-1 overflow-x-auto border-b border-outline">
      {tabs.map((tab) => (
        <button
          key={tab.id}
          role="tab"
          type="button"
          aria-selected={tab.id === active}
          onClick={() => onChange(tab.id)}
          className={`-mb-px flex items-center gap-2 border-b-2 px-4 py-3 text-sm font-semibold whitespace-nowrap ${
            tab.id === active ? "border-primary text-primary" : "border-transparent text-muted hover:text-ink"
          }`}
        >
          <Icon name={tab.icon} className="!text-[18px]" />
          {tab.label}
          {tab.count !== undefined && (
            <span className="rounded-full bg-neutral-tint px-1.5 text-xs text-on-neutral-tint">{tab.count}</span>
          )}
        </button>
      ))}
    </div>
  );
}

/** Fraud score on a 0–1 bar with the 0.3 / 0.6 thresholds of the fraud agent. */
export function FraudGauge({ score }: { score: number | null }) {
  const value = score ?? 0;
  const color = value >= 0.6 ? "bg-axa-red" : value >= 0.3 ? "bg-warning" : "bg-success";
  return (
    <div>
      <div className="flex items-baseline justify-between">
        <span className="text-sm text-muted">Score de fraude</span>
        <span className="font-mono text-2xl font-semibold">{score === null ? "—" : value.toFixed(2)}</span>
      </div>
      <div className="relative mt-2 h-3 rounded-full bg-neutral-tint" aria-label={`score ${value.toFixed(2)}`}>
        <div className={`h-3 rounded-full ${color}`} style={{ width: `${Math.min(100, value * 100)}%` }} />
        {[0.3, 0.6].map((t) => (
          <span key={t} className="absolute top-[-4px] h-5 w-px bg-ink" style={{ left: `${t * 100}%` }} />
        ))}
      </div>
      <div className="relative mt-1 h-4 text-xs text-muted">
        <span className="absolute left-0">0</span>
        <span className="absolute -translate-x-1/2" style={{ left: "30%" }}>0,3 moyen</span>
        <span className="absolute -translate-x-1/2" style={{ left: "60%" }}>0,6 élevé</span>
        <span className="absolute right-0">1</span>
      </div>
    </div>
  );
}

export function Kpi({ label, value, hint }: { label: string; value: ReactNode; hint?: string }) {
  return (
    <div className="rounded-md border border-outline bg-surface p-6">
      <p className="text-sm text-muted">{label}</p>
      <p className="mt-2 text-[32px] leading-10 font-semibold text-primary tabular-nums">{value}</p>
      {hint && <p className="mt-1 text-xs text-muted">{hint}</p>}
    </div>
  );
}
