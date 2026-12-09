/**
 * Évaluation : métriques d'exactitude, tableau des cas (attendu vs observé),
 * métriques du modèle de fraude (split test Kaggle) avec matrice de confusion.
 */
import { useCallback, useEffect, useState } from 'react';
import {
  Check,
  FlaskConical,
  Gauge,
  Loader2,
  Play,
  Quote,
  RefreshCw,
  Route,
  ScanSearch,
  ShieldCheck,
  Timer,
  TriangleAlert,
  X,
} from 'lucide-react';
import { api, ApiError } from '../api';
import type { EvaluationCase, EvaluationResult } from '../types';
import { PageLoader } from '../components/Spinner';
import { StatCard } from '../components/StatCard';
import { Badge } from '../components/Badge';
import { EmptyState } from '../components/EmptyState';
import { useAuth } from '../auth';
import { useToast } from '../components/Toast';
import { fmtDateTime, fmtMs, fmtPercent } from '../utils';

function CheckIcon({ ok }: { ok: boolean }) {
  return ok ? (
    <Check className="h-4 w-4 text-emerald-400" aria-label="Vérification réussie" />
  ) : (
    <X className="h-4 w-4 text-rose-400" aria-label="Vérification échouée" />
  );
}

function ConfusionMatrix({ matrix }: { matrix: number[][] }) {
  // [[TN, FP], [FN, TP]] — classe positive : fraude
  const [tn, fp, fn, tp] = [matrix[0]?.[0] ?? 0, matrix[0]?.[1] ?? 0, matrix[1]?.[0] ?? 0, matrix[1]?.[1] ?? 0];
  const cells = [
    { label: 'Vrais négatifs (non-fraude)', value: tn, cls: 'text-emerald-300 border-emerald-500/40' },
    { label: 'Faux positifs (alertes excessives)', value: fp, cls: 'text-amber-300 border-amber-500/40' },
    { label: 'Faux négatifs (fraudes manquées)', value: fn, cls: 'text-rose-300 border-rose-500/40' },
    { label: 'Vrais positifs (fraudes détectées)', value: tp, cls: 'text-emerald-300 border-emerald-500/40' },
  ];
  return (
    <div className="grid grid-cols-2 gap-3">
      {cells.map((c) => (
        <div key={c.label} className={`rounded-xl border bg-slate-925 p-4 text-center ${c.cls}`}>
          <p className="text-2xl font-bold tabular-nums">{c.value.toLocaleString('fr-FR')}</p>
          <p className="mt-1 text-xs leading-tight text-slate-400">{c.label}</p>
        </div>
      ))}
    </div>
  );
}

export default function EvaluationPage() {
  const { user } = useAuth();
  const toast = useToast();
  const [result, setResult] = useState<EvaluationResult | null>(null);
  const [loading, setLoading] = useState(true);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const isAdmin = user?.role === 'admin';

  const load = useCallback(() => {
    setLoading(true);
    setError(null);
    api
      .getEvaluation()
      .then(setResult)
      .catch((err: unknown) => {
        // 404 : l'évaluation n'a jamais été lancée (ou route absente d'un
        // backend plus ancien) — on affiche l'état « jamais lancée ».
        if (err instanceof ApiError && err.status === 404) {
          setResult({
            available: false,
            hint: 'Aucune campagne d’évaluation enregistrée. Lancez l’évaluation pour produire les métriques.',
          });
          return;
        }
        const message = err instanceof ApiError ? err.message : 'Erreur inconnue';
        setError(message);
      })
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const run = async () => {
    if (running) return;
    setRunning(true);
    setError(null);
    try {
      const res = await api.runEvaluation();
      setResult({ ...res, available: true });
      toast.push('Évaluation terminée avec succès.', 'success');
    } catch (err) {
      if (err instanceof ApiError) {
        setError(err.message);
        toast.push(`Échec de l’évaluation : ${err.message}`, 'error');
      } else {
        setError('Erreur réseau pendant l’évaluation.');
        toast.push('Erreur réseau pendant l’évaluation.', 'error');
      }
    } finally {
      setRunning(false);
    }
  };

  if (loading) return <PageLoader label="Chargement des résultats d’évaluation…" />;

  if (error && !result) {
    return (
      <EmptyState
        icon={TriangleAlert}
        title="Évaluation indisponible"
        description={error}
        action={
          <button type="button" className="btn-primary" onClick={load}>
            Réessayer
          </button>
        }
      />
    );
  }

  // ---------------------------------------------- jamais lancée
  if (!result || !result.available) {
    return (
      <div className="space-y-6">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-white">Évaluation</h1>
          <p className="mt-1 text-sm text-slate-400">
            Protocole officiel : dossiers de démonstration et cas synthétiques exécutés de bout en
            bout, puis comparés aux résultats attendus du dépôt.
          </p>
        </div>
        <EmptyState
          icon={FlaskConical}
          title="Aucune campagne d’évaluation enregistrée"
          description={
            result?.hint ??
            'Lancez l’évaluation pour mesurer l’exactitude des décisions, du routage et du score de fraude.'
          }
          action={
            isAdmin ? (
              <button type="button" className="btn-primary px-6" onClick={run} disabled={running}>
                {running ? (
                  <>
                    <Loader2 className="h-4 w-4 animate-spin" aria-hidden />
                    Évaluation en cours… (environ 30 s)
                  </>
                ) : (
                  <>
                    <Play className="h-4 w-4" aria-hidden />
                    Lancer l’évaluation
                  </>
                )}
              </button>
            ) : (
              <p className="text-sm text-slate-500">
                Seul un administrateur peut lancer une campagne d’évaluation.
              </p>
            )
          }
        />
        {running && (
          <div className="flex items-center justify-center gap-3 text-sm text-slate-400">
            <Loader2 className="h-4 w-4 animate-spin text-indigo-400" aria-hidden />
            Le protocole traite tous les cas de bout en bout (OCR, images, contrat, fraude,
            arbitrage). Veuillez patienter…
          </div>
        )}
      </div>
    );
  }

  const summary = result.summary ?? {};
  const cases: EvaluationCase[] = result.cases ?? [];
  const fraudMetrics = result.fraud_model_test_metrics;
  const nPass = summary.n_pass ?? cases.filter((c) => c.pass).length;
  const nCases = summary.n_cases ?? cases.length;
  const allPass = nPass === nCases;

  return (
    <div className="space-y-6">
      {/* En-tête */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-white">Évaluation</h1>
          <p className="mt-1 text-sm text-slate-400">
            {result.label ? `Campagne : ${result.label} · ` : ''}
            {result.run_at ? `exécutée le ${fmtDateTime(result.run_at)}` : ''}
            {result.id != null ? ` · exécution #${result.id}` : ''}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Badge color={allPass ? 'emerald' : 'rose'} title={`${nPass}/${nCases} cas réussis`}>
            {allPass ? (
              <>
                <ShieldCheck className="h-3 w-3" /> {nPass}/{nCases} cas réussis
              </>
            ) : (
              <>
                <TriangleAlert className="h-3 w-3" /> {nPass}/{nCases} cas réussis
              </>
            )}
          </Badge>
          {isAdmin && (
            <button type="button" className="btn-secondary" onClick={run} disabled={running}>
              {running ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" aria-hidden />
                  Évaluation en cours…
                </>
              ) : (
                <>
                  <RefreshCw className="h-4 w-4" aria-hidden />
                  Relancer l’évaluation
                </>
              )}
            </button>
          )}
        </div>
      </div>

      {running && (
        <div className="flex items-center justify-center gap-3 rounded-xl border border-slate-800 bg-slate-900/60 px-4 py-3 text-sm text-slate-400">
          <Loader2 className="h-4 w-4 animate-spin text-indigo-400" aria-hidden />
          Le protocole s’exécute de bout en bout ; les résultats ci-dessous seront remplacés à la
          fin de la campagne.
        </div>
      )}

      {/* Métriques système */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard
          title="Exactitude décision"
          value={fmtPercent(summary.decision_accuracy, 0)}
          icon={ShieldCheck}
          accent={summary.decision_accuracy === 1 ? 'emerald' : 'amber'}
          sub="décision finale vs attendu"
        />
        <StatCard
          title="Exactitude routage"
          value={fmtPercent(summary.routing_accuracy, 0)}
          icon={Route}
          accent={summary.routing_accuracy === 1 ? 'emerald' : 'amber'}
          sub="routage automatic/human vs attendu"
        />
        <StatCard
          title="Risque fraude"
          value={fmtPercent(summary.fraud_risk_accuracy, 0)}
          icon={Gauge}
          accent={summary.fraud_risk_accuracy === 1 ? 'emerald' : 'amber'}
          sub="bucket de risque vs attendu"
        />
        <StatCard
          title="Taux de revue humaine"
          value={fmtPercent(summary.human_review_rate, 0)}
          icon={ScanSearch}
          accent="amber"
          sub="part des cas arbitrés par un humain"
        />
        <StatCard
          title="Citations requises"
          value={fmtPercent(summary.required_citations_rate, 0)}
          icon={Quote}
          accent={summary.required_citations_rate === 1 ? 'emerald' : 'amber'}
          sub="citations attendues présentes"
        />
        <StatCard
          title="Validité des citations"
          value={fmtPercent(summary.citation_validity_rate, 0)}
          icon={ShieldCheck}
          accent="emerald"
          sub="100 % exigé — garde anti-hallucination"
        />
        <StatCard
          title="Conformité schéma"
          value={fmtPercent(summary.schema_conformity_rate, 0)}
          icon={ShieldCheck}
          accent="emerald"
          sub="EvidenceStore conforme au contrat officiel"
        />
        <StatCard
          title="Latence moyenne"
          value={fmtMs(summary.avg_latency_ms)}
          icon={Timer}
          accent="sky"
          sub={`p95 : ${fmtMs(summary.p95_latency_ms)}`}
        />
      </div>

      {/* Tableau des cas */}
      <section className="card-plain overflow-hidden" aria-label="Cas d'évaluation">
        <div className="border-b border-slate-800 px-4 py-3">
          <h2 className="text-sm font-semibold uppercase tracking-wide text-slate-300">
            Cas d’évaluation ({cases.length})
          </h2>
        </div>
        {cases.length === 0 ? (
          <div className="p-6">
            <EmptyState icon={FlaskConical} title="Aucun cas" description="La campagne ne contient aucun cas." />
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[980px] text-sm">
              <thead>
                <tr className="border-b border-slate-800 text-left text-xs uppercase tracking-wide text-slate-500">
                  <th className="px-4 py-3 font-medium">Dossier</th>
                  <th className="px-4 py-3 font-medium">Scénario</th>
                  <th className="px-4 py-3 font-medium">Attendu</th>
                  <th className="px-4 py-3 font-medium">Observé</th>
                  <th className="px-4 py-3 font-medium">Vérifications</th>
                  <th className="px-4 py-3 font-medium">Latence</th>
                  <th className="px-4 py-3 font-medium">Résultat</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {cases.map((c) => (
                  <tr key={c.claim_id} className="align-top transition hover:bg-slate-800/40">
                    <td className="px-4 py-3 font-mono text-xs text-indigo-300">
                      {c.claim_id}
                      {c.source && <p className="mt-1 text-[10px] text-slate-600">{c.source}</p>}
                    </td>
                    <td className="max-w-[180px] px-4 py-3 text-slate-300">
                      {c.scenario || '—'}
                    </td>
                    <td className="px-4 py-3 text-xs text-slate-400">
                      <p>
                        Décision :{' '}
                        <span className="font-mono text-slate-200">
                          {c.expected?.coverage_decision ?? '—'}
                        </span>
                      </p>
                      <p>
                        Routage :{' '}
                        <span className="font-mono text-slate-200">{c.expected?.route ?? '—'}</span>
                      </p>
                      <p>
                        Risque :{' '}
                        <span className="font-mono text-slate-200">{c.expected?.fraud_risk ?? '—'}</span>
                      </p>
                    </td>
                    <td className="px-4 py-3 text-xs text-slate-200">
                      <p>
                        Décision :{' '}
                        <span className="font-mono">{c.observed?.decision ?? '—'}</span>
                      </p>
                      <p>
                        Routage : <span className="font-mono">{c.observed?.route ?? '—'}</span>
                      </p>
                      <p>
                        Score :{' '}
                        <span className="font-mono tabular-nums">
                          {c.observed?.fraud_score != null
                            ? `${c.observed.fraud_score.toFixed(1)} (${c.observed?.fraud_risk_bucket ?? '—'})`
                            : '—'}
                        </span>
                      </p>
                    </td>
                    <td className="px-4 py-3">
                      <div className="flex gap-1.5" title="decision · route · fraude · citations · validité · schéma">
                        {['decision', 'route', 'fraud_risk', 'required_citations', 'citations_valid', 'schema_official'].map(
                          (key) => {
                            const ok = c.checks?.[key];
                            return (
                              <span
                                key={key}
                                title={`${key} : ${ok === true ? 'réussi' : ok === false ? 'échoué' : 'n/d'}`}
                              >
                                {ok === true ? (
                                  <CheckIcon ok />
                                ) : ok === false ? (
                                  <CheckIcon ok={false} />
                                ) : (
                                  <span className="text-xs text-slate-600">–</span>
                                )}
                              </span>
                            );
                          },
                        )}
                      </div>
                    </td>
                    <td className="px-4 py-3 tabular-nums text-slate-300">
                      {c.latency_ms != null ? fmtMs(c.latency_ms) : '—'}
                    </td>
                    <td className="px-4 py-3">
                      <Badge color={c.pass ? 'emerald' : 'rose'}>
                        {c.pass ? 'PASS' : 'FAIL'}
                      </Badge>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* Métriques du modèle de fraude */}
      {fraudMetrics ? (
        <section className="card" aria-label="Métriques du modèle de fraude">
          <h2 className="text-sm font-semibold uppercase tracking-wide text-slate-300">
            Métriques du modèle de fraude (split test Kaggle 3 084 dossiers)
          </h2>
          <p className="mt-1 text-xs text-slate-500">
            {fraudMetrics.model ?? 'Modèle'} · seuil de décision ML : {fraudMetrics.threshold ?? '—'} ·{' '}
            {fraudMetrics.dataset ?? 'jeu de données inconnu'}
          </p>
          <div className="mt-4 grid grid-cols-2 gap-4 sm:grid-cols-4">
            <MiniMetric label="Exactitude (accuracy)" value={fmtPercent(fraudMetrics.accuracy)} />
            <MiniMetric label="Précision fraude" value={fmtPercent(fraudMetrics.precision_fraud)} />
            <MiniMetric label="Rappel fraude" value={fmtPercent(fraudMetrics.recall_fraud)} />
            <MiniMetric label="Score F1" value={fraudMetrics.f1_fraud != null ? fraudMetrics.f1_fraud.toFixed(4) : '—'} />
          </div>
          {fraudMetrics.confusion_matrix && (
            <div className="mt-5 max-w-lg">
              <p className="label">Matrice de confusion (classe positive : fraude)</p>
              <ConfusionMatrix matrix={fraudMetrics.confusion_matrix} />
            </div>
          )}
          {fraudMetrics.note && (
            <p className="mt-5 rounded-lg border border-slate-800 bg-slate-925 p-3 text-xs leading-relaxed text-slate-400">
              {fraudMetrics.note}
            </p>
          )}
          <p className="mt-3 text-xs text-slate-500">
            Les métriques système ci-dessus portent sur le jeu d’évaluation de démonstration ; les
            métriques du modèle portent sur son split de test Kaggle jamais vu à l’entraînement. Les
            deux jeux ne doivent pas être confondus.
          </p>
        </section>
      ) : (
        <section className="card text-sm text-slate-400" aria-label="Métriques du modèle de fraude">
          <h2 className="mb-2 text-sm font-semibold uppercase tracking-wide text-slate-300">
            Métriques du modèle de fraude
          </h2>
          <p>
            Les métriques du modèle de fraude (split test Kaggle) sont produites par la campagne
            POST /evaluation/run. {isAdmin ? 'Relancez une évaluation pour les afficher.' : 'Un administrateur peut relancer une évaluation.'}
          </p>
        </section>
      )}
    </div>
  );
}

function MiniMetric({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-lg border border-slate-800 bg-slate-925 p-3 text-center">
      <p className="text-lg font-semibold tabular-nums text-slate-100">{value}</p>
      <p className="mt-0.5 text-xs text-slate-400">{label}</p>
    </div>
  );
}
