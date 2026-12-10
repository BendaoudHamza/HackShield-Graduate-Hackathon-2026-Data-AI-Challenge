import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, ApiError } from "../api/client";
import type { StoredRun } from "../api/types";
import { Banner, Button, Card, DecisionBadge, ErrorBox, ErrorChip, Icon, Kpi, Loading, RiskDot, RouteBadge } from "../components/ui";
import { formatDate, formatEur, formatPct, INCIDENT_LABEL } from "../lib/format";
import { useAsync } from "../lib/useAsync";

function routeShare(runs: StoredRun[], route: StoredRun["route"]): string {
  return runs.length ? formatPct(runs.filter((r) => r.route === route).length / runs.length) : "—";
}

/** Screen 1: KPIs, demo cases (run the pipeline) and the last run of each claim. */
export default function Dashboard() {
  const navigate = useNavigate();
  const runs = useAsync(() => api.claims());
  const cases = useAsync(() => api.cases());
  const [running, setRunning] = useState<string | null>(null);
  const [runError, setRunError] = useState<string | null>(null);

  async function run(claimId: string) {
    setRunning(claimId);
    setRunError(null);
    try {
      await api.runCase(claimId);
      navigate(`/dossiers/${encodeURIComponent(claimId)}`);
    } catch (err) {
      // A 422 still stores the run: open it to show its error states.
      if (err instanceof ApiError && err.status === 422) navigate(`/dossiers/${encodeURIComponent(claimId)}`);
      else setRunError(err instanceof Error ? err.message : String(err));
    } finally {
      setRunning(null);
    }
  }

  const list = runs.data ?? [];

  return (
    <div className="space-y-8">
      <div className="flex items-end justify-between">
        <div>
          <h1 className="text-[28px] leading-9 font-semibold text-ink">Dossiers sinistres auto</h1>
          <p className="text-muted">Chaque décision est justifiée par des preuves et des clauses citées.</p>
        </div>
        <Link to="/nouveau">
          <Button icon="add">Nouveau dossier</Button>
        </Link>
      </div>

      <div className="grid grid-cols-2 gap-6 lg:grid-cols-4">
        <Kpi label="Dossiers traités" value={runs.data ? list.length : "—"} />
        <Kpi label="Décisions automatiques" value={routeShare(list, "automatic")} />
        <Kpi label="Revue humaine" value={routeShare(list, "human_review")} />
        <Kpi label="Revue fraude" value={routeShare(list, "fraud_review")} />
      </div>

      <Card title="Cas de démonstration">
        {runError && <div className="mb-4"><Banner tone="danger" icon="error" title="L'analyse a échoué">{runError}</Banner></div>}
        {cases.loading && <Loading />}
        {cases.error && <ErrorBox message={cases.error.message} onRetry={cases.reload} />}
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
          {cases.data?.map((c) => (
            <div key={c.claim_id} className="flex flex-col rounded-md border border-outline p-4">
              <div className="flex items-center justify-between">
                <span className="font-mono text-sm font-semibold text-primary">{c.claim_id}</span>
                <span className="text-xs text-muted">{c.incident_type ? (INCIDENT_LABEL[c.incident_type] ?? c.incident_type) : c.source}</span>
              </div>
              <p className="mt-2 flex-1 text-sm text-ink">{c.description}</p>
              <Button
                variant="secondary"
                icon={running === c.claim_id ? "progress_activity" : "play_arrow"}
                className="mt-4"
                disabled={running !== null}
                onClick={() => void run(c.claim_id)}
              >
                {running === c.claim_id ? "Analyse en cours…" : "Lancer l'analyse"}
              </Button>
            </div>
          ))}
        </div>
      </Card>

      <Card
        title="Dossiers traités récemment"
        actions={<Button variant="secondary" icon="refresh" onClick={runs.reload}>Actualiser</Button>}
      >
        {runs.loading && <Loading />}
        {runs.error && <ErrorBox message={runs.error.message} onRetry={runs.reload} />}
        {runs.data && list.length === 0 && (
          <p className="flex items-center gap-2 text-muted"><Icon name="inbox" />Aucun dossier traité : lancez un cas de démonstration.</p>
        )}
        {list.length > 0 && (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-outline text-xs text-muted uppercase">
                <tr>
                  {["Dossier", "Date", "Décision", "Route", "Risque fraude", "Montant éligible", "États d'erreur"].map((h) => (
                    <th key={h} className="px-3 py-2 font-semibold">{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {list.map((r) => (
                  <tr key={r.run_id} className="border-b border-outline last:border-0 hover:bg-primary-tint">
                    <td className="px-3 py-3">
                      <Link to={`/dossiers/${encodeURIComponent(r.claim_id)}`} className="font-mono font-semibold text-primary hover:underline">
                        {r.claim_id}
                      </Link>
                    </td>
                    <td className="px-3 py-3 text-muted">{formatDate(r.created_at, true)}</td>
                    <td className="px-3 py-3"><DecisionBadge decision={r.coverage_decision} /></td>
                    <td className="px-3 py-3"><RouteBadge route={r.route} /></td>
                    <td className="px-3 py-3"><RiskDot risk={r.fraud_risk} score={r.fraud_score} /></td>
                    <td className="px-3 py-3 text-right tabular-nums">{formatEur(r.eligible_amount_eur)}</td>
                    <td className="px-3 py-3">
                      <div className="flex flex-wrap gap-1">
                        {r.error_states.length ? r.error_states.map((s) => <ErrorChip key={s} state={s} />) : <span className="text-muted">—</span>}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
}
