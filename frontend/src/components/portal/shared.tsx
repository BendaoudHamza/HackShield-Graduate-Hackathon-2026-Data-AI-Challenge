"use client";
import { useState, type FormEvent, type ReactNode } from "react";
import Image from "next/image";
import { ArrowUpRight } from "lucide-react";
import { Button } from "@/components/ui/button";
import type {
  Evidence,
  InvestigationGraph,
  FraudSignalDetail,
} from "@/lib/types";

export type Role = "admin" | "investigator" | "customer";
export type User = {
  username: string;
  email: string;
  role: Role;
  active: boolean;
  manager: string | null;
};
export type Claim = {
  id: string;
  title: string;
  status: string;
  version: number | null;
  amount: string | number | null;
  requested: string[];
  created: string | null;
  customer?: string | null;
  investigator?: string | null;
};
export type Detail = Claim & {
  attachments?: { id: string; name: string; type: string }[];
  evidence?: Evidence[];
  graph?: InvestigationGraph;
  risk_band?: string;
  signals?: FraudSignalDetail[];
  decision?: {
    decision: string;
    route: string;
    explanation: string;
    citations: string[];
    fraud_score: number | null;
  };
};
export type Usage = {
  invocations: number;
  retries: number;
  failures: number;
  input_tokens_reported: number;
  output_tokens_reported: number;
};
export type Metrics = {
  processed_claims: number;
  route_rates: Record<string, number | null>;
  decision_distribution: Record<string, number>;
  review_workload: Record<string, number>;
  daily_first_completions: Record<string, number>;
  model_usage: Record<string, Record<string, Record<string, Usage>>>;
  average_processing_ms: number | null;
  p95_processing_ms: number | null;
  estimated_processing_usd: string | null;
};
export type Dashboard = {
  user: User;
  claims: Claim[];
  accounts?: User[];
  analytics?: Metrics;
  audit?: { actor: string; subject: string; action: string; at: string }[];
};
export const roles = {
  admin: "Management",
  investigator: "Investigation",
  customer: "Customer",
};
export const words = (s: string) => s.replaceAll("_", " ");
export const states: Record<string, string> = {
  covered: "Approved",
  not_covered: "Coverage excluded",
  missing: "Documents needed",
  investigation: "Under review",
  failed: "Processing interrupted",
  queued: "Submitted",
  running: "Processing",
  received: "Received",
  completed: "Processed",
};
export function Status({ value }: { value: string }) {
  return (
    <span className={"cs-status s-" + value}>
      <i />
      {states[value] || words(value)}
    </span>
  );
}
export function Brand() {
  return (
    <span className="cs-brand">
      <Image src="/portal/axa.svg" alt="AXA" width={40} height={40} unoptimized />
      ClaimShield
    </span>
  );
}
export function Panel({
  title,
  side,
  children,
}: {
  title: string;
  side?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section className="cs-panel">
      <div className="cs-panel-heading">
        <h2>{title}</h2>
        {side}
      </div>
      {children}
    </section>
  );
}
export function Empty({ children }: { children: ReactNode }) {
  return <p className="cs-empty">{children}</p>;
}
export function Jump({
  children,
  onClick,
}: {
  children: ReactNode;
  onClick: () => void;
}) {
  return (
    <button className="cs-link" onClick={onClick}>
      {children}
      <ArrowUpRight size={15} />
    </button>
  );
}
export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}
export async function api<T>(
  path: string,
  method = "GET",
  body?: FormData | object,
): Promise<T> {
  const form = body instanceof FormData;
  const response = await fetch("/portal-api" + path, {
    method,
    cache: "no-store",
    headers: {
      "x-portal-request": "1",
      ...(!form && body ? { "Content-Type": "application/json" } : {}),
    },
    body: body ? (form ? body : JSON.stringify(body)) : undefined,
  });
  if (!response.ok) {
    const e = await response.json().catch(() => ({}));
    if (response.status === 401 && path !== "/login")
      window.dispatchEvent(new Event("portal-expired"));
    throw new ApiError(
      response.status,
      typeof e.detail === "string"
        ? words(e.detail)
        : "Please check the fields and try again.",
    );
  }
  return response.json();
}
export function ActionForm({
  run,
  label,
  children,
  after,
}: {
  run: (form: FormData) => Promise<unknown>;
  label: string;
  children: ReactNode;
  after?: () => void;
}) {
  const [busy, setBusy] = useState(false),
    [error, setError] = useState(""),
    [success, setSuccess] = useState(false);
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const target = e.currentTarget;
    setBusy(true);
    setError("");
    setSuccess(false);
    try {
      await run(new FormData(target));
      setSuccess(true);
      target.reset();
      after?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Request failed");
    } finally {
      setBusy(false);
    }
  }
  return (
    <form className="cs-form" onSubmit={submit}>
      {children}
      <div className="cs-actions">
        <Button type="submit" disabled={busy} className="cs-primary">
          {busy ? "Working…" : label}
        </Button>
        {success && <span role="status">Saved</span>}
      </div>
      {error && (
        <p role="alert" className="cs-error">
          {error}
        </p>
      )}
    </form>
  );
}
export function Field({
  name,
  children,
}: {
  name: string;
  children: ReactNode;
}) {
  return (
    <label className="cs-field">
      <span>{name}</span>
      {children}
    </label>
  );
}
export const eur = (n: string | number) =>
  new Intl.NumberFormat("en", { style: "currency", currency: "EUR" }).format(
    Number(n),
  );
export const dateLabel = (v: string | null) =>
  v
    ? new Date(v).toLocaleDateString("en", {
        month: "short",
        day: "numeric",
        year: "numeric",
      })
    : "—";
