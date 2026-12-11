import { useCallback, useEffect, useState } from 'react';
import { History, RefreshCw, TriangleAlert } from 'lucide-react';
import { api, ApiError } from '../api';
import type { AuditEvent } from '../types';
import { PageLoader } from '../components/Spinner';
import { Badge } from '../components/Badge';
import { EmptyState } from '../components/EmptyState';
import { Pagination } from '../components/Pagination';
import { fmtDateTime } from '../utils';
import { useToast } from '../components/Toast';
import { useI18n, useLabels } from '../i18n';

const PAGE_SIZE = 20;

export default function AuditPage() {
  const toast = useToast();
  const { t } = useI18n();
  const labels = useLabels();
  const [events, setEvents] = useState<AuditEvent[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [claimIdFilter, setClaimIdFilter] = useState('');
  const [levelFilter, setLevelFilter] = useState('');
  const [page, setPage] = useState(1);

  const load = useCallback(
    (filters: { claimId: string; level: string }) => {
      setLoading(true);
      setError(null);
      api
        .listAudit({
          claim_id: filters.claimId.trim() || undefined,
          level: filters.level || undefined,
          limit: 200,
        })
        .then((res) => setEvents(res.items))
        .catch((err: unknown) => {
          const message = err instanceof ApiError ? err.message : t('common.unknownError');
          setError(message);
          toast.push(t('audit.loadFailToast', { m: message }), 'error');
        })
        .finally(() => setLoading(false));
    },
    [t, toast],
  );

  useEffect(() => {
    load({ claimId: claimIdFilter, level: levelFilter });
  }, [claimIdFilter, levelFilter, load]);

  const totalPages = Math.max(1, Math.ceil(events.length / PAGE_SIZE));
  const pageItems = events.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE);

  return (
    <div className="space-y-8">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-3xl font-bold tracking-tight bg-gradient-to-r from-white via-slate-200 to-slate-400 bg-clip-text ">
            {t('audit.title')}
          </h1>
          <p className="mt-1 text-sm font-medium text-slate-400">{t('audit.subtitle')}</p>
        </div>
        <button
          type="button"
          className="inline-flex items-center gap-2 rounded-xl border border-slate-700/50 bg-slate-800/50 px-4 py-2.5 text-sm font-semibold text-slate-200 shadow-sm transition-all duration-200 hover:bg-slate-700/50 hover:scale-[1.02] active:scale-[0.98] disabled:opacity-50 disabled:hover:scale-100"
          onClick={() => load({ claimId: claimIdFilter, level: levelFilter })}
          disabled={loading}
        >
          <RefreshCw className={`h-4 w-4 ${loading ? 'animate-spin' : ''}`} aria-hidden />
          {t('common.refresh')}
        </button>
      </div>

      <div className="grid grid-cols-1 gap-4 rounded-2xl border border-slate-800/60 bg-slate-900/50 p-5 shadow-xl shadow-black/20 backdrop-blur-xl sm:grid-cols-3">
        <div className="sm:col-span-2">
          <label htmlFor="audit-claim" className="mb-1.5 block text-xs font-semibold uppercase tracking-wider text-slate-400">
            {t('audit.claimLabel')}
          </label>
          <input
            id="audit-claim"
            type="search"
            value={claimIdFilter}
            onChange={(e) => {
              setPage(1);
              setClaimIdFilter(e.target.value);
            }}
            placeholder={t('audit.claimPh')}
            className="w-full rounded-xl border border-slate-700/50 bg-slate-950/50 px-3 py-2.5 text-sm text-slate-200 placeholder-slate-500 outline-none transition-all duration-200 focus:border-indigo-500/50 focus:bg-slate-950/80 focus:ring-2 focus:ring-indigo-500/20"
          />
        </div>
        <div>
          <label htmlFor="audit-level" className="mb-1.5 block text-xs font-semibold uppercase tracking-wider text-slate-400">
            {t('audit.level')}
          </label>
          <select
            id="audit-level"
            value={levelFilter}
            onChange={(e) => {
              setPage(1);
              setLevelFilter(e.target.value);
            }}
            className="w-full rounded-xl border border-slate-700/50 bg-slate-950/50 px-3 py-2.5 text-sm text-slate-200 outline-none transition-all duration-200 focus:border-indigo-500/50 focus:bg-slate-950/80 focus:ring-2 focus:ring-indigo-500/20"
          >
            <option value="">{t('audit.allLevels')}</option>
            {['info', 'warning', 'error'].map((code) => (
              <option key={code} value={code}>
                {labels.level(code)}
              </option>
            ))}
          </select>
        </div>
      </div>

      <div className="overflow-hidden rounded-2xl border border-slate-800/60 bg-slate-900/50 shadow-xl shadow-black/20 backdrop-blur-xl">
        {loading && events.length === 0 ? (
          <div className="flex min-h-[400px] items-center justify-center">
            <PageLoader label={t('audit.loading')} />
          </div>
        ) : error && events.length === 0 ? (
          <div className="p-8">
            <EmptyState
              icon={TriangleAlert}
              title={t('audit.unavailable')}
              description={error}
              action={
                <button
                  type="button"
                  className="inline-flex items-center gap-2 rounded-xl bg-indigo-600 px-4 py-2.5 text-sm font-semibold text-white shadow-lg shadow-indigo-500/20 transition-all duration-200 hover:bg-indigo-500 hover:scale-[1.02] active:scale-[0.98]"
                  onClick={() => load({ claimId: claimIdFilter, level: levelFilter })}
                >
                  {t('common.retry')}
                </button>
              }
            />
          </div>
        ) : events.length === 0 ? (
          <div className="p-8">
            <EmptyState
              icon={History}
              title={t('audit.noEvents')}
              description={t('audit.noEventsDesc')}
            />
          </div>
        ) : (
          <>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[860px] text-sm">
                <thead>
                  <tr className="border-b border-slate-800/60 bg-slate-950/30 text-start text-xs uppercase tracking-wider text-slate-400">
                    <th className="px-6 py-4 font-semibold">{t('audit.thTs')}</th>
                    <th className="px-6 py-4 font-semibold">{t('audit.thClaim')}</th>
                    <th className="px-6 py-4 font-semibold">{t('audit.thActor')}</th>
                    <th className="px-6 py-4 font-semibold">{t('audit.thEvent')}</th>
                    <th className="px-6 py-4 font-semibold">{t('audit.thLevel')}</th>
                    <th className="px-6 py-4 font-semibold">{t('audit.thDetails')}</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/60">
                  {pageItems.map((ev, i) => (
                    <tr key={`${ev.ts}-${i}`} className="group align-top transition-colors duration-200 hover:bg-indigo-500/5">
                      <td className="whitespace-nowrap px-6 py-4 text-sm text-slate-400">
                        {fmtDateTime(ev.ts)}
                      </td>
                      <td className="px-6 py-4">
                        {ev.claim_id ? (
                          <span className="inline-flex items-center rounded-md bg-indigo-500/10 px-2 py-1 font-mono text-xs font-semibold text-indigo-400 ring-1 ring-inset ring-indigo-500/20">
                            {ev.claim_id}
                          </span>
                        ) : (
                          <span className="text-slate-600">—</span>
                        )}
                      </td>
                      <td className="px-6 py-4 text-sm font-medium text-slate-300">{ev.actor}</td>
                      <td className="px-6 py-4 font-mono text-xs font-medium text-slate-200">{ev.event}</td>
                      <td className="px-6 py-4">
                        <Badge
                          color={
                            ev.level === 'error' ? 'rose' : ev.level === 'warning' ? 'amber' : 'sky'
                          }
                        >
                          {labels.level(ev.level)}
                        </Badge>
                      </td>
                      <td className="px-6 py-4">
                        {ev.payload && Object.keys(ev.payload).length > 0 ? (
                          <details className="group/details">
                            <summary className="cursor-pointer list-none text-xs font-medium text-slate-400 transition-colors hover:text-indigo-400 flex items-center gap-1.5">
                              <svg className="h-3 w-3 transition-transform group-open/details:rotate-90" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 5l7 7-7 7" />
                              </svg>
                              {t('audit.payload', { n: Object.keys(ev.payload).length })}
                            </summary>
                            <pre className="mt-2 max-h-56 overflow-y-auto rounded-xl border border-slate-800 bg-slate-950/80 p-3 text-xs font-mono text-slate-300">
                              {JSON.stringify(ev.payload, null, 2)}
                            </pre>
                          </details>
                        ) : (
                          <span className="text-xs text-slate-600">—</span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="border-t border-slate-800/60 bg-slate-950/20 px-6 py-4">
              <Pagination
                page={page}
                pageSize={PAGE_SIZE}
                total={events.length}
                onPageChange={setPage}
              />
            </div>
          </>
        )}
      </div>

      <p className="text-center text-xs font-medium text-slate-600">{t('audit.footer')}</p>
    </div>
  );
}