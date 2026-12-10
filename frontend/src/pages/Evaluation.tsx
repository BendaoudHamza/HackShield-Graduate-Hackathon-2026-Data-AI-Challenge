import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { CaseOutcome, EvalReport, ReportInfo } from "../api/types";
import { Badge, Card, DecisionBadge, ErrorBox, Icon, Kpi, Loading, RouteBadge } from "../components/ui";
import { formatEur, formatMs, formatPct, formatScore, ROUTE_LABEL } from "../lib/format";
import { useAsync } from "../lib/useAsync";

const ROUTES = ["automatic", "human_review", "fraud_review"] as const;

function reportLabel(r: ReportInfo): string {
  const parts = [r.split, r.mode];
  if (r.fault !== "none") parts.push(`panne ${r.fault}`);
  return `${r.blind ? "Officiel (aveugle) · " : ""}${parts.join(" · ")} — ${r.cases} cas`;
}

/** Default report: the frozen blind run of the hidden split, else the first one. */
function pickDefault(reports: ReportInfo[]): string | null {
  return (reports.find((r) => r.blind && r.split === "hidden") ?? reports[0])?.name ?? null;
}

function Confusion({ matrix }: { matrix: Record<string, Record<string, number>> }) {
  const max = Math.max(1, ...ROUTES.flatMap((e) => ROUTES.map((p) => matrix[e]?.[p] ?? 0)));
  return (
    <table className="w-full text-sm">
      <thead>
        <tr>
          <th className="p-2 text-left text-xs text-muted">Attendu ↓ / Prédit →</th>
          {ROUTES.map((r) => <th key={r} className="p-2 text-xs text-muted">{ROUTE_LABEL[r]}</th>)}
        </tr>
      </thead>
      <tbody>
        {ROUTES.map((expected) => (
          <tr key={expected}>
            <th className="p-2 text-left text-xs font-semibold">{ROUTE_LABEL[expected]}</th>
            {ROUTES.map((predicted) => {
              const n = matrix[expected]?.[predicted] ?? 0;
              const diagonal = expected === predicted;
              return (
                <td key={predicted} className="p-1">
                  <div
                    title={`Attendu ${ROUTE_LABEL[expected]}, prédit ${ROUTE_LABEL[predicted]} : ${n}`}
                    className={`rounded py-3 text-center font-semibold tabular-nums ${n === 0 ? "text-muted" : "text-ink"} ${
                      !diagonal && n > 0 ? "ring-2 ring-axa-red" : ""
                    }`}
                    style={{ background: n === 0 ? "var(--color-panel)" : `color-mix(in srgb, var(--color-primary) ${10 + (n / max) * 30}%, white)` }}
                  >
                    {n}
                  </div>
                </td>
              );
            })}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** Distribution of fraud scores (10 bins), with the 0.3 / 0.6 thresholds. */
function ScoreHistogram({ outcomes }: { outcomes: CaseOutcome[] }) {
  const [hover, setHover] = useState<number | null>(null);
  const scores = outcomes.map((o) => o.fraud_score).filter((s): s is number => s !== null);
  const bins = Array.from({ length: 10 }, (_, i) => scores.filter((s) => Math.min(9, Math.floor(s * 10)) === i).length);
  const max = Math.max(1, ...bins);
  return (
    <div>
      <div className="relative flex h-40 items-end gap-0.5 border-b border-outline-strong">
        {bins.map((n, i) => (
          <div
            key={i}
            className="relative flex h-full flex-1 items-end"
            onMouseEnter={() => setHover(i)}
            onMouseLeave={() => setHover(null)}
          >
            <div
              className={`w-full rounded-t ${hover === i ? "bg-blue-600" : "bg-primary"}`}
              style={{ height: `${(n / max) * 100}%`, minHeight: n ? 2 : 0 }}
            />
            {hover === i && (
              <div className="absolute bottom-full left-1/2 z-10 mb-1 -translate-x-1/2 rounded border border-outline bg-surface px-2 py-1 text-xs whitespace-nowrap">
                {(i / 10).toFixed(1)}–{((i + 1) / 10).toFixed(1)} : <strong>{n}</strong> cas
              </div>
            )}
          </div>
        ))}
        {[0.3, 0.6].map((t) => (
          <span key={t} className="pointer-events-none absolute top-0 bottom-0 border-l border-dashed border-ink" style={{ left: `${t * 100}%` }} />
        ))}
      </div>
      <div className="relative mt-1 h-4 text-xs text-muted">
        <span className="absolute left-0">0</span>
        <span className="absolute -translate-x-1/2" style={{ left: "30%" }}>0,3</span>
        <span className="absolute -translate-x-1/2" style={{ left: "60%" }}>0,6</span>
        <span className="absolute right-0">1</span>
      </div>
      <p className="mt-2 text-xs text-muted">{scores.length} cas avec un score (sans devis, le score est inconnu).</p>
    </div>
  );
}

function Check({ ok }: { ok: boolean }) {
  return <Icon name={ok ? "check" : "close"} className={ok ? "text-success" : "text-axa-red"} />;
}

/** Screen 6: evaluation reports produced by `python -m vericlaim.evaluation`. */
export default function Evaluation() {
  const reports = useAsync(() => api.reports());
  const [name, setName] = useState<string | null>(null);
  useEffect(() => {
    if (reports.data && name === null) setName(pickDefault(reports.data));
  }, [reports.data, name]);
  const report = useAsync<EvalReport | null>(() => (name ? api.report(name) : Promise.resolve(null)), [name]);
  const info = reports.data?.find((r) => r.name === name);
  const m = report.data?.metrics;

  return (
    <div className="space-y-8">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-[28px] leading-9 font-semibold">Évaluation</h1>
          <p className="text-muted">Jeux générés à partir des règles métier ; le jeu caché a été exécuté une fois, à l'aveugle.</p>
        </div>
        {reports.data && reports.data.length > 0 && (
          <label className="text-sm">
            <span className="mr-2 font-semibold">Rapport</span>
            <select
              value={name ?? ""}
              onChange={(e) => setName(e.target.value)}
              className="rounded border border-outline-strong bg-surface px-3 py-2"
            >
              {reports.data.map((r) => <option key={r.name} value={r.name}>{reportLabel(r)}</option>)}
            </select>
          </label>
        )}
      </div>

      {reports.loading && <Loading />}
      {reports.error && <ErrorBox message={reports.error.message} onRetry={reports.reload} />}
      {reports.data?.length === 0 && <p className="text-muted">Aucun rapport : lancez « python -m vericlaim.evaluation all ».</p>}
      {report.loading && name && <Loading label="Chargement du rapport…" />}
      {report.error && <ErrorBox message={report.error.message} onRetry={report.reload} />}

      {m && report.data && (
        <>
          <div className="flex flex-wrap gap-2 text-sm">
            {info?.blind && <Badge tone="info" icon="visibility_off">Exécution aveugle (gelée)</Badge>}
            <Badge tone="neutral">split {report.data.config.split}</Badge>
            <Badge tone="neutral">mode {report.data.config.mode}</Badge>
            <Badge tone="neutral">recherche {report.data.config.retrieval}</Badge>
            {report.data.config.fault !== "none" && <Badge tone="warning" icon="bolt">panne simulée : {report.data.config.fault}</Badge>}
            {report.data.config.commit && <Badge tone="neutral">commit {report.data.config.commit.slice(0, 7)}</Badge>}
          </div>

          <div className="grid grid-cols-2 gap-6 lg:grid-cols-5">
            <Kpi label="Décision" value={formatPct(m.decision_accuracy, 1)} hint={`${m.cases} cas`} />
            <Kpi label="Routage" value={formatPct(m.routing_accuracy, 1)} />
            <Kpi label="Correspondance exacte" value={formatPct(m.exact_match, 1)} hint="décision, route, risque, clauses, montant" />
            <Kpi label="F1 fraude" value={m.fraud.f1 === null ? "n/a" : formatScore(m.fraud.f1)} />
            <Kpi label="Paiements dangereux" value={m.unsafe_payments} hint="paiement auto. alors qu'une revue était attendue" />
          </div>

          <div className="grid gap-6 lg:grid-cols-2">
            <Card title="Matrice de confusion (route)">
              <Confusion matrix={m.route_confusion} />
            </Card>
            <Card title="Distribution des scores de fraude">
              <ScoreHistogram outcomes={report.data.outcomes} />
            </Card>
          </div>

          <div className="grid gap-6 lg:grid-cols-[1fr_2fr]">
            <Card title="Autres indicateurs">
              <dl className="grid grid-cols-2 gap-y-3 text-sm">
                <dt className="text-muted">Rappel des clauses</dt><dd className="text-right tabular-nums">{formatPct(m.clause_recall, 1)}</dd>
                <dt className="text-muted">Citations valides</dt><dd className="text-right tabular-nums">{formatPct(m.valid_citation_rate, 1)}</dd>
                <dt className="text-muted">Montant exact</dt><dd className="text-right tabular-nums">{formatPct(m.amount_accuracy, 1)}</dd>
                <dt className="text-muted">Risque exact</dt><dd className="text-right tabular-nums">{formatPct(m.risk_accuracy, 1)}</dd>
                <dt className="text-muted">Précision / rappel fraude</dt>
                <dd className="text-right tabular-nums">{formatScore(m.fraud.precision)} / {formatScore(m.fraud.recall)}</dd>
                <dt className="text-muted">Latence p50 / p95</dt>
                <dd className="text-right tabular-nums">{formatMs(m.latency_ms.p50)} / {formatMs(m.latency_ms.p95)}</dd>
                <dt className="text-muted">Plantages</dt><dd className="text-right tabular-nums">{m.crashed}</dd>
              </dl>
            </Card>
            <Card title="Par type de perturbation">
              <table className="w-full text-sm">
                <thead className="border-b border-outline text-xs text-muted uppercase">
                  <tr>
                    <th className="px-2 py-2 text-left">Perturbation</th>
                    <th className="px-2 py-2 text-right">Cas</th>
                    <th className="px-2 py-2 text-right">Décision</th>
                    <th className="px-2 py-2 text-right">Route</th>
                    <th className="px-2 py-2 text-right">Exact</th>
                  </tr>
                </thead>
                <tbody>
                  {Object.entries(m.per_perturbation).map(([p, s]) => (
                    <tr key={p} className="border-b border-outline last:border-0">
                      <td className="px-2 py-2 font-mono text-xs">{p}</td>
                      <td className="px-2 py-2 text-right tabular-nums">{s.cases}</td>
                      <td className="px-2 py-2 text-right tabular-nums">{formatPct(s.decision)}</td>
                      <td className="px-2 py-2 text-right tabular-nums">{formatPct(s.route)}</td>
                      <td className={`px-2 py-2 text-right font-semibold tabular-nums ${s.exact < 1 ? "text-on-danger-tint" : ""}`}>{formatPct(s.exact)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </Card>
          </div>

          <Card title="Détail par cas">
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="border-b border-outline text-xs text-muted uppercase">
                  <tr>
                    {["Dossier", "Perturbation", "Décision", "Route", "Score", "Clauses", "Montant", "États d'erreur"].map((h) => (
                      <th key={h} className="px-2 py-2 text-left">{h}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {report.data.outcomes.map((o) => {
                    const decisionOk = o.decision === o.expected_decision;
                    const routeOk = o.route === o.expected_route;
                    const clausesOk = o.required_clauses.every((c) => o.clauses.includes(c));
                    const amountOk = o.expected_amount === null || o.amount === o.expected_amount;
                    return (
                      <tr key={o.claim_id} className="border-b border-outline last:border-0">
                        <td className="px-2 py-2 font-mono text-xs">{o.claim_id}</td>
                        <td className="px-2 py-2 font-mono text-xs text-muted">{o.perturbation}</td>
                        <td className="px-2 py-2"><span className="flex items-center gap-1"><Check ok={decisionOk} /><DecisionBadge decision={o.decision} /></span></td>
                        <td className="px-2 py-2"><span className="flex items-center gap-1"><Check ok={routeOk} /><RouteBadge route={o.route} /></span></td>
                        <td className="px-2 py-2 tabular-nums">{formatScore(o.fraud_score)}</td>
                        <td className="px-2 py-2"><span className="flex items-center gap-1"><Check ok={clausesOk} /><span className="font-mono text-xs">{o.clauses.join(", ") || "—"}</span></span></td>
                        <td className="px-2 py-2"><span className="flex items-center gap-1"><Check ok={amountOk} /><span className="tabular-nums whitespace-nowrap">{formatEur(o.amount)}</span></span></td>
                        <td className="px-2 py-2 font-mono text-xs text-muted">{o.error_states.join(", ") || "—"}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </Card>
        </>
      )}
    </div>
  );
}
