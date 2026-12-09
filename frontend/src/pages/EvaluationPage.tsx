/**
 * Évaluation : métriques d'exactitude, tableau des cas (attendu vs observé),
 * métriques du modèle de fraude (split test Kaggle) avec matrice de confusion — i18n + RTL.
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
import { useI18n } from '../i18n';

function CheckIcon({ ok }: { ok: boolean }) {
  const { t } = useI18n();
  return ok ? (
    <Check className="h-4 w-4 text-emerald-400" aria-label={t('eval.checkOkAria')} />
  ) : (
    <X className="h-4 w-4 text-rose-400" aria-label={t('eval.checkFailAria')} />
  );
}

function ConfusionMatrix({ matrix }: { matrix: number[][] }) {
  // [[TN, FP], [FN, TP]] — classe positive : fraude
  const { t } = useI18n();
  const [tn, fp, fn, tp] = [
    matrix[0]?.[0] ?? 0,
    matrix[0]?.[1] ?? 0,
    matrix[1]?.[0] ?? 0,
    matrix[1]?.[1] ?? 0,
  ];
  const cells = [
    { label: t('eval.cmTN'), value: tn, cls: 'text-emerald-300 border-emerald-500/40' },
    { label: t('eval.cmFP'), value: fp, cls: 'text-amber-300 border-amber-500/40' },
    { label: t('eval.cmFN'), value: fn, cls: 'text-rose-300 border-rose-500/40' },
    { label: t('eval.cmTP'), value: tp, cls: 'text-emerald-300 border-emerald-500/40' },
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
  const { t } = useI18n();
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
          setResult({ available: false, hint: t('eval.noCampaignHint') });
          return;
        }
        const message = err instanceof ApiError ? err.message : t('common.unknownError');
        setError(message);
      })
      .finally(() => setLoading(false));
    // eslint-disable-next-line react-hooks/exhaustive-deps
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
      toast.push(t('eval.doneToast'), 'success');
    } catch (err) {
      if (err instanceof ApiError) {
        setError(err.message);
        toast.push(t('eval.failToast', { m: err.message }), 'error');
      } else {
        setError(t('eval.network'));
        toast.push(t('eval.network'), 'error');
      }
    } finally {
      setRunning(false);
    }
  };

  if (loading) return <PageLoader label={t('eval.loading')} />;

  if (error && !result) {
    return (
      <EmptyState
        icon={TriangleAlert}
        title={t('eval.unavailable')}
        description={error}
        action={
          <button type="button" className="btn-primary" onClick={load}>
            {t('common.retry')}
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
          <h1 className="text-2xl font-semibold tracking-tight text-slate-100">{t('eval.title')}</h1>
          <p className="mt-1 text-sm text-slate-400">{t('eval.subtitle')}</p>
        </div>
        <EmptyState
          icon={FlaskConical}
          title={t('eval.noCampaign')}
          description={result?.hint ?? t('eval.noCampaignDesc')}
          action={
            isAdmin ? (
              <button type="button" className="btn-primary px-6" onClick={run} disabled={running}>
                {running ? (
                  <>
                    <Loader2 className="h-4 w-4 animate-spin" aria-hidden />
                    {t('eval.running')}
                  </>
                ) : (
                  <>
                    <Play className="h-4 w-4" aria-hidden />
                    {t('eval.run')}
                  </>
                )}
              </button>
            ) : (
              <p className="text-sm text-slate-500">{t('eval.adminOnly')}</p>
            )
          }
        />
        {running && (
          <div className="flex items-center justify-center gap-3 text-sm text-slate-400">
            <Loader2 className="h-4 w-4 animate-spin text-indigo-400" aria-hidden />
            {t('eval.wait')}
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
          <h1 className="text-2xl font-semibold tracking-tight text-slate-100">{t('eval.title')}</h1>
          <p className="mt-1 text-sm text-slate-400">
            {result.label ? t('eval.campaign', { l: result.label }) : ''}
            {result.run_at ? t('eval.runAt', { d: fmtDateTime(result.run_at) }) : ''}
            {result.id != null ? ` ${t('eval.runId', { n: result.id })}` : ''}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Badge color={allPass ? 'emerald' : 'rose'} title={`${nPass}/${nCases}`}>
            {allPass ? (
              <>
                <ShieldCheck className="h-3 w-3" /> {t('eval.pass', { n: nPass, c: nCases })}
              </>
            ) : (
              <>
                <TriangleAlert className="h-3 w-3" /> {t('eval.pass', { n: nPass, c: nCases })}
              </>
            )}
          </Badge>
          {isAdmin && (
            <button type="button" className="btn-secondary" onClick={run} disabled={running}>
              {running ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" aria-hidden />
                  {t('eval.runningShort')}
                </>
              ) : (
                <>
                  <RefreshCw className="h-4 w-4" aria-hidden />
                  {t('eval.rerun')}
                </>
              )}
            </button>
          )}
        </div>
      </div>

      {running && (
        <div className="flex items-center justify-center gap-3 rounded-xl border border-slate-800 bg-slate-900/60 px-4 py-3 text-sm text-slate-400">
          <Loader2 className="h-4 w-4 animate-spin text-indigo-400" aria-hidden />
          {t('eval.runningBanner')}
        </div>
      )}

      {/* Métriques système */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard
          title={t('eval.kpiDecision')}
          value={fmtPercent(summary.decision_accuracy, 0)}
          icon={ShieldCheck}
          accent={summary.decision_accuracy === 1 ? 'emerald' : 'amber'}
          sub={t('eval.kpiDecisionSub')}
        />
        <StatCard
          title={t('eval.kpiRouting')}
          value={fmtPercent(summary.routing_accuracy, 0)}
          icon={Route}
          accent={summary.routing_accuracy === 1 ? 'emerald' : 'amber'}
          sub={t('eval.kpiRoutingSub')}
        />
        <StatCard
          title={t('eval.kpiFraudRisk')}
          value={fmtPercent(summary.fraud_risk_accuracy, 0)}
          icon={Gauge}
          accent={summary.fraud_risk_accuracy === 1 ? 'emerald' : 'amber'}
          sub={t('eval.kpiFraudRiskSub')}
        />
        <StatCard
          title={t('eval.kpiReviewRate')}
          value={fmtPercent(summary.human_review_rate, 0)}
          icon={ScanSearch}
          accent="amber"
          sub={t('eval.kpiReviewRateSub')}
        />
        <StatCard
          title={t('eval.kpiCitationsReq')}
          value={fmtPercent(summary.required_citations_rate, 0)}
          icon={Quote}
          accent={summary.required_citations_rate === 1 ? 'emerald' : 'amber'}
          sub={t('eval.kpiCitationsReqSub')}
        />
        <StatCard
          title={t('eval.kpiCitationsValid')}
          value={fmtPercent(summary.citation_validity_rate, 0)}
          icon={ShieldCheck}
          accent="emerald"
          sub={t('eval.kpiCitationsValidSub')}
        />
        <StatCard
          title={t('eval.kpiSchema')}
          value={fmtPercent(summary.schema_conformity_rate, 0)}
          icon={ShieldCheck}
          accent="emerald"
          sub={t('eval.kpiSchemaSub')}
        />
        <StatCard
          title={t('eval.kpiLatency')}
          value={fmtMs(summary.avg_latency_ms)}
          icon={Timer}
          accent="sky"
          sub={t('eval.kpiLatencySub', { v: fmtMs(summary.p95_latency_ms) })}
        />
      </div>

      {/* Tableau des cas */}
      <section className="card-plain overflow-hidden" aria-label={t('eval.casesAria')}>
        <div className="border-b border-slate-800 px-4 py-3">
          <h2 className="text-sm font-semibold uppercase tracking-wide text-slate-300">
            {t('eval.cases', { n: cases.length })}
          </h2>
        </div>
        {cases.length === 0 ? (
          <div className="p-6">
            <EmptyState
              icon={FlaskConical}
              title={t('eval.noCases')}
              description={t('eval.noCasesDesc')}
            />
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[980px] text-sm">
              <thead>
                <tr className="border-b border-slate-800 text-start text-xs uppercase tracking-wide text-slate-500">
                  <th className="px-4 py-3 font-medium">{t('eval.thClaim')}</th>
                  <th className="px-4 py-3 font-medium">{t('eval.thScenario')}</th>
                  <th className="px-4 py-3 font-medium">{t('eval.thExpected')}</th>
                  <th className="px-4 py-3 font-medium">{t('eval.thObserved')}</th>
                  <th className="px-4 py-3 font-medium">{t('eval.thChecks')}</th>
                  <th className="px-4 py-3 font-medium">{t('eval.thLatency')}</th>
                  <th className="px-4 py-3 font-medium">{t('eval.thResult')}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {cases.map((c) => (
                  <tr key={c.claim_id} className="align-top transition hover:bg-slate-800/40">
                    <td className="px-4 py-3 font-mono text-xs text-indigo-300">
                      {c.claim_id}
                      {c.source && <p className="mt-1 text-[10px] text-slate-600">{c.source}</p>}
                    </td>
                    <td className="max-w-[180px] px-4 py-3 text-slate-300">{c.scenario || '—'}</td>
                    <td className="px-4 py-3 text-xs text-slate-400">
                      <p>
                        {t('eval.expDecision')}{' '}
                        <span className="font-mono text-slate-200">
                          {c.expected?.coverage_decision ?? '—'}
                        </span>
                      </p>
                      <p>
                        {t('eval.expRoute')}{' '}
                        <span className="font-mono text-slate-200">{c.expected?.route ?? '—'}</span>
                      </p>
                      <p>
                        {t('eval.expRisk')}{' '}
                        <span className="font-mono text-slate-200">
                          {c.expected?.fraud_risk ?? '—'}
                        </span>
                      </p>
                    </td>
                    <td className="px-4 py-3 text-xs text-slate-200">
                      <p>
                        {t('eval.expDecision')}{' '}
                        <span className="font-mono">{c.observed?.decision ?? '—'}</span>
                      </p>
                      <p>
                        {t('eval.expRoute')} <span className="font-mono">{c.observed?.route ?? '—'}</span>
                      </p>
                      <p>
                        {t('eval.expScore')}{' '}
                        <span className="font-mono tabular-nums">
                          {c.observed?.fraud_score != null
                            ? `${c.observed.fraud_score.toFixed(1)} (${c.observed?.fraud_risk_bucket ?? '—'})`
                            : '—'}
                        </span>
                      </p>
                    </td>
                    <td className="px-4 py-3">
                      <div className="flex gap-1.5" title={t('eval.checksTip')}>
                        {[
                          'decision',
                          'route',
                          'fraud_risk',
                          'required_citations',
                          'citations_valid',
                          'schema_official',
                        ].map((key) => {
                          const ok = c.checks?.[key];
                          return (
                            <span
                              key={key}
                              title={`${key} : ${
                                ok === true
                                  ? t('eval.checkOk')
                                  : ok === false
                                    ? t('eval.checkFail')
                                    : t('eval.checkNd')
                              }`}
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
                        })}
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
        <section className="card" aria-label={t('eval.fraudMetricsAria')}>
          <h2 className="text-sm font-semibold uppercase tracking-wide text-slate-300">
            {t('eval.fraudMetrics')}
          </h2>
          <p className="mt-1 text-xs text-slate-500">
            {t('eval.fraudMetricsSub', {
              m: fraudMetrics.model ?? t('eval.model'),
              t: fraudMetrics.threshold ?? '—',
              d: fraudMetrics.dataset ?? t('eval.unknownDataset'),
            })}
          </p>
          <div className="mt-4 grid grid-cols-2 gap-4 sm:grid-cols-4">
            <MiniMetric label={t('eval.mmAccuracy')} value={fmtPercent(fraudMetrics.accuracy)} />
            <MiniMetric label={t('eval.mmPrecision')} value={fmtPercent(fraudMetrics.precision_fraud)} />
            <MiniMetric label={t('eval.mmRecall')} value={fmtPercent(fraudMetrics.recall_fraud)} />
            <MiniMetric
              label={t('eval.mmF1')}
              value={fraudMetrics.f1_fraud != null ? fraudMetrics.f1_fraud.toFixed(4) : '—'}
            />
          </div>
          {fraudMetrics.confusion_matrix && (
            <div className="mt-5 max-w-lg">
              <p className="label">{t('eval.confMatrix')}</p>
              <ConfusionMatrix matrix={fraudMetrics.confusion_matrix} />
            </div>
          )}
          {fraudMetrics.note && (
            <p className="mt-5 rounded-lg border border-slate-800 bg-slate-925 p-3 text-xs leading-relaxed text-slate-400">
              {fraudMetrics.note}
            </p>
          )}
          <p className="mt-3 text-xs text-slate-500">{t('eval.disclaimer')}</p>
        </section>
      ) : (
        <section className="card text-sm text-slate-400" aria-label={t('eval.fraudMetricsAria')}>
          <h2 className="mb-2 text-sm font-semibold uppercase tracking-wide text-slate-300">
            {t('eval.fraudMetricsShort')}
          </h2>
          <p>
            {t('eval.noFraudMetrics')}{' '}
            {isAdmin ? t('eval.rerunHint') : t('eval.adminRerunHint')}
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
