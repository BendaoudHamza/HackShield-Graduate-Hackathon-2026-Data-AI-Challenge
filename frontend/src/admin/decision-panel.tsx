"use client";

import Link from "next/link";

import type { Clause, DecisionOut } from "./api";
import { DECISION_LABEL, ROUTE, day, money, moment } from "./ui";

/** What each route means for the person reading the claim. */
const ROUTE_MEANING: Record<string, string> = {
  automatic: "The system settled this claim on its own. No action is needed.",
  human_review: "The system could not settle this claim alone. A claims handler decides.",
  fraud_review: "Signs of possible fraud. Nobody is accused: a person checks before any payment.",
};

/** The line of the routing table that decided (arbiter.py), in words. */
export const RULE_TEXT: Record<number, string> = {
  1: "The claim or its policy could not be used.",
  2: "The incident is outside the policy dates (C-01).",
  3: "The event is excluded, or its guarantee was not bought.",
  4: "Required evidence is missing or unreadable, so a person looks (C-03).",
  5: "The evidence contradicts itself, or shows review signals (C-04).",
  6: "A person decides: no clause found, an unclear or large amount, or a weak fact.",
  7: "Covered, minus the deductible (C-01, C-05).",
};

/** The amount the contract allows, worked out from the claim when the system left it empty. */
export interface Allowance {
  amount: number | null;
  claimed: number | null;
  estimate: number | null;
  deductible: number | null;
}

const ROUTE_ACCENT: Record<string, string> = {
  automatic: "border-l-ok",
  human_review: "border-l-warn",
  fraud_review: "border-l-danger",
};

/**
 * One fraud signal, as the arbiter writes it: 'name (weight): text (ev-a, ev-b)'. The record ids are kept for
 * the audit section; the reader gets a title, the sentence and the weight.
 */
export function readSignal(raw: string) {
  const m = raw.match(/^([a-z0-9_]+) \(([\d.]+)\): (.*)$/);
  if (!m) return { title: raw, text: "", weight: null as number | null };
  const text = m[3].replace(/\s*\((?:ev-[^)]*)\)\s*$/, "").replace(/\b\d{4}-\d{2}-\d{2}\b/g, (iso) => day(iso) ?? iso)
    .replace(/(\d[\d,]*)\.00 EUR/g, "€$1");
  const title = m[1].replaceAll("_", " ");
  return { title: title.charAt(0).toUpperCase() + title.slice(1), text: text.charAt(0).toUpperCase() + text.slice(1), weight: Number(m[2]) };
}

/** The score against the review threshold, as a bar: the line marks where a person must look. */
function ScoreBar({ score, threshold }: { score: number; threshold: number }) {
  const high = score >= threshold;
  return (
    <div>
      <div className="flex items-baseline justify-between text-[13px] text-ink-3">
        <span>Fraud score</span>
        <span className={`text-[15px] font-semibold tabular ${high ? "text-danger" : "text-ink"}`}>{score.toFixed(2)}</span>
      </div>
      <div className="relative mt-1.5 h-2 rounded-full bg-paper-2" role="img"
           aria-label={`Fraud score ${score.toFixed(2)}, review from ${threshold.toFixed(2)}`}>
        <div className={`h-2 rounded-full ${high ? "bg-danger" : "bg-ok"}`} style={{ width: `${Math.min(100, score * 100)}%` }} />
        <span className="absolute -top-1 h-4 w-[2px] rounded bg-ink" style={{ left: `${threshold * 100}%` }} />
      </div>
      <div className="mt-1 text-[12.5px] text-ink-3">A person looks from {threshold.toFixed(2)}</div>
    </div>
  );
}

/**
 * The decision, first on the claim page: where the claim went and why, the amount the contract allows, the
 * fraud signals in plain words, and the contract clauses it rests on.
 */
export function DecisionPanel({ decision, clauses: clauseTexts = [], allowance }: {
  decision: DecisionOut | null;
  clauses?: Clause[];
  allowance?: Allowance;
}) {
  if (!decision) {
    return (
      <section className="rounded-[var(--radius-card)] border border-dashed border-line-2 bg-surface px-6 py-5">
        <h2 className="font-serif text-[20px] font-semibold text-ink">Not decided yet</h2>
        <p className="mt-1 text-[15px] text-ink-2">The photos and documents are still being read. The decision appears here when they are done.</p>
      </section>
    );
  }
  const r = decision.record;
  const route = ROUTE[r.route] ?? { label: r.route, tone: "slate" as const };
  const clauses = r.citations.filter((c) => /^C-\d+/.test(c));
  const signals = r.fraud_signals.map(readSignal);

  return (
    <section className={`overflow-hidden rounded-[var(--radius-card)] border border-line border-l-4 bg-surface ${ROUTE_ACCENT[r.route] ?? "border-l-line-2"}`}>
      <div className="grid gap-6 px-6 py-5 lg:grid-cols-[minmax(0,1fr)_260px]">
        <div className="min-w-0">
          <div className="text-[12.5px] font-semibold uppercase tracking-[0.1em] text-ink-3">Decision</div>
          <h2 className="mt-1 font-serif text-[26px] font-semibold leading-tight text-ink">{route.label}</h2>
          <p className="mt-1 text-[15px] text-ink-2">{ROUTE_MEANING[r.route] ?? ""}</p>

          {signals.length > 0 && (
            <div className="mt-5">
              <h3 className="text-[14px] font-semibold text-ink">Why</h3>
              <ul className="mt-2 space-y-2">
                {signals.map((s) => (
                  <li key={s.title} className="flex gap-3 text-[14.5px] leading-snug">
                    <span aria-hidden className="mt-[7px] h-1.5 w-1.5 shrink-0 rounded-full bg-danger" />
                    <span><strong className="font-semibold text-ink">{s.title}.</strong> <span className="text-ink-2">{s.text}</span></span>
                  </li>
                ))}
              </ul>
            </div>
          )}

          {clauses.length > 0 && (
            <div className="mt-5">
              <h3 className="text-[14px] font-semibold text-ink">
                Contract clauses{r.contract_version != null && <span className="font-normal text-ink-3"> · general conditions v{r.contract_version}</span>}
              </h3>
              <ul className="mt-2 space-y-2">
                {clauses.map((c) => {
                  const clause = clauseTexts.find((k) => k.clause_id === c);
                  return (
                    <li key={c} className="rounded-[var(--radius-field)] border border-line bg-paper-2/40 px-3.5 py-2.5 text-[14px]">
                      <div className="font-semibold text-ink">{c}{clause ? ` · ${clause.title}` : ""}</div>
                      {clause ? <p className="mt-1 whitespace-pre-line leading-relaxed text-ink-2">{clause.text}</p>
                        : <Link href="/admin/contract" className="text-brand underline-offset-4 hover:underline">Read it in the general conditions</Link>}
                    </li>
                  );
                })}
              </ul>
            </div>
          )}

          <details className="group mt-5 text-[14px]">
            <summary className="cursor-pointer select-none font-semibold text-brand marker:text-ink-4">Full explanation</summary>
            <p className="mt-2 leading-relaxed text-ink-2">{r.explanation}</p>
          </details>
        </div>

        <dl className="space-y-4 rounded-[var(--radius-field)] bg-paper-2/60 p-4 lg:self-start">
          <div>
            <dt className="text-[13px] text-ink-3">Coverage</dt>
            <dd className="text-[16px] font-semibold text-ink">{DECISION_LABEL[r.decision] ?? r.decision}</dd>
          </div>
          <div>
            <dt className="text-[13px] text-ink-3">Amount the contract allows</dt>
            <dd className="text-[20px] font-semibold text-ink tabular">
              {r.eligible_amount_eur != null ? money(r.eligible_amount_eur) : allowance?.amount != null ? money(allowance.amount)
                : <span className="text-[16px] text-ink-3">Cannot be worked out</span>}
            </dd>
            {r.eligible_amount_eur == null && allowance && (
              <dd className="mt-1 text-[12.5px] leading-snug text-ink-3">
                {allowance.amount != null ? "If covered: " : "Needs "}
                {allowance.estimate != null && allowance.claimed != null
                  ? `the lower of claimed ${money(allowance.claimed)} and estimate ${money(allowance.estimate)}`
                  : allowance.claimed != null ? `claimed ${money(allowance.claimed)} (no estimate read)`
                  : allowance.estimate != null ? `estimate ${money(allowance.estimate)}` : "an amount claimed or an estimate"}
                {allowance.deductible != null && `, minus the deductible ${money(allowance.deductible)}`}.
              </dd>
            )}
          </div>
          {/* "unknown": the arbiter did not weigh fraud (rules 1 and 4), so a 0.00 score would read as "low". */}
          {r.fraud_risk === "unknown" ? (
            <div className="text-[13px] text-ink-3">
              <div className="flex items-baseline justify-between">
                <span>Fraud risk</span>
                <span className="text-[15px] font-semibold text-ink">Unknown</span>
              </div>
              <p className="mt-1 text-[12.5px] leading-snug">Not weighed: the evidence is incomplete, and missing evidence is not a sign of fraud.</p>
            </div>
          ) : (
            <ScoreBar score={r.fraud_score} threshold={r.review_threshold} />
          )}
          <div className="border-t border-line pt-3 text-[12.5px] leading-snug text-ink-3">
            <span className="block text-ink-2">{RULE_TEXT[r.rule] ?? `Routing rule ${r.rule}.`}</span>
            Decided {moment(decision.decided_at)}{decision.times_decided > 1 ? ` · decided ${decision.times_decided} times` : ""}
          </div>
        </dl>
      </div>
    </section>
  );
}
