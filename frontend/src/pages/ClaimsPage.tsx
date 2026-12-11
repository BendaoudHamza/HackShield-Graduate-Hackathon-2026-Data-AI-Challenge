import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { ClipboardList, FilePlus2, Search, TriangleAlert } from 'lucide-react';
import { api, ApiError } from '../api';
import type { ClaimListResponse, ClaimOut } from '../types';
import { PageLoader } from '../components/Spinner';
import { DecisionBadge, FraudScoreBadge, StatusBadge } from '../components/DecisionBadge';
import { EmptyState } from '../components/EmptyState';
import { Pagination } from '../components/Pagination';
import { fmtDateTime } from '../utils';
import { useToast } from '../components/Toast';
import { useI18n, useLabels } from '../i18n';

const PAGE_SIZE = 10;

export default function ClaimsPage() {
  const toast = useToast();
  const { t } = useI18n();
  const labels = useLabels();
  const [data, setData] = useState<ClaimListResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [q, setQ] = useState('');
  const [status, setStatus] = useState('');
  const [decision, setDecision] = useState('');
  const [page, setPage] = useState(1);
  const debounceRef = useRef<number | null>(null);
  const [qInput, setQInput] = useState('');

  const load = (opts: { q: string; status: string; decision: string; page: number }) => {
    setLoading(true);
    setError(null);
    api
      .listClaims({
        q: opts.q || undefined,
        status: opts.status || undefined,
        decision: opts.decision || undefined,
        page: opts.page,
        page_size: PAGE_SIZE,
      })
      .then((res) => setData(res))
      .catch((err: unknown) => {
        const message = err instanceof ApiError ? err.message : t('common.unknownError');
        setError(message);
        toast.push(t('claims.loadFailToast', { m: message }), 'error');
      })
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    load({ q, status, decision, page });
  }, [q, status, decision, page]);

  const onSearchInput = (value: string) => {
    setQInput(value);
    if (debounceRef.current) window.clearTimeout(debounceRef.current);
    debounceRef.current = window.setTimeout(() => {
      setPage(1);
      setQ(value.trim());
    }, 350);
  };

  const items: ClaimOut[] = data?.items ?? [];

  return (
    <div className="space-y-8">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-3xl font-bold tracking-tight bg-gradient-to-r from-white via-slate-200 to-slate-400 bg-clip-text ">
            {t('claims.title')}
          </h1>
          <p className="mt-1 text-sm font-medium text-slate-400">
            {data
              ? t('claims.total', { n: data.total.toLocaleString('fr-FR') })
              : t('claims.loadingCount')}
          </p>
        </div>
        <Link
          to="/claims/new"
          className="inline-flex items-center gap-2 rounded-xl bg-indigo-600 px-4 py-2.5 text-sm font-semibold text-white shadow-lg shadow-indigo-500/20 transition-all duration-200 hover:bg-indigo-500 hover:scale-[1.02] active:scale-[0.98]"
        >
          <FilePlus2 className="h-4 w-4" />
          {t('claims.new')}
        </Link>
      </div>

      <div className="grid grid-cols-1 gap-4 rounded-2xl border border-slate-800/60 bg-slate-900/50 p-5 shadow-xl shadow-black/20 backdrop-blur-xl sm:grid-cols-2 lg:grid-cols-4">
        <div className="relative sm:col-span-2">
          <label htmlFor="claim-search" className="sr-only">
            {t('claims.search')}
          </label>
          <Search className="pointer-events-none absolute start-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-500" />
          <input
            id="claim-search"
            type="search"
            value={qInput}
            onChange={(e) => onSearchInput(e.target.value)}
            placeholder={t('claims.searchPh')}
            className="w-full rounded-xl border border-slate-700/50 bg-slate-950/50 px-9 py-2.5 text-sm text-slate-200 placeholder-slate-500 outline-none transition-all duration-200 focus:border-indigo-500/50 focus:bg-slate-950/80 focus:ring-2 focus:ring-indigo-500/20"
          />
        </div>
        <div>
          <label htmlFor="filter-status" className="sr-only">
            {t('claims.filterStatus')}
          </label>
          <select
            id="filter-status"
            value={status}
            onChange={(e) => {
              setPage(1);
              setStatus(e.target.value);
            }}
            className="w-full rounded-xl border border-slate-700/50 bg-slate-950/50 px-3 py-2.5 text-sm text-slate-200 outline-none transition-all duration-200 focus:border-indigo-500/50 focus:bg-slate-950/80 focus:ring-2 focus:ring-indigo-500/20"
          >
            <option value="">{t('claims.allStatuses')}</option>
            {['received', 'processing', 'decided', 'failed', 'needs_human_review', 'closed'].map(
              (code) => (
                <option key={code} value={code}>
                  {labels.status(code)}
                </option>
              ),
            )}
          </select>
        </div>
        <div>
          <label htmlFor="filter-decision" className="sr-only">
            {t('claims.filterDecision')}
          </label>
          <select
            id="filter-decision"
            value={decision}
            onChange={(e) => {
              setPage(1);
              setDecision(e.target.value);
            }}
            className="w-full rounded-xl border border-slate-700/50 bg-slate-950/50 px-3 py-2.5 text-sm text-slate-200 outline-none transition-all duration-200 focus:border-indigo-500/50 focus:bg-slate-950/80 focus:ring-2 focus:ring-indigo-500/20"
          >
            <option value="">{t('claims.allDecisions')}</option>
            <option value="COVERED">{labels.decision('COVERED')}</option>
            <option value="NOT_COVERED">{labels.decision('NOT_COVERED')}</option>
            <option value="HUMAN_REVIEW">{labels.decision('HUMAN_REVIEW')}</option>
          </select>
        </div>
      </div>

      <div className="overflow-hidden rounded-2xl border border-slate-800/60 bg-slate-900/50 shadow-xl shadow-black/20 backdrop-blur-xl">
        {loading && !data ? (
          <div className="flex min-h-[400px] items-center justify-center">
            <PageLoader label={t('claims.loading')} />
          </div>
        ) : error && !data ? (
          <div className="p-8">
            <EmptyState
              icon={TriangleAlert}
              title={t('claims.loadFail')}
              description={error}
              action={
                <button
                  type="button"
                  className="inline-flex items-center gap-2 rounded-xl bg-indigo-600 px-4 py-2.5 text-sm font-semibold text-white shadow-lg shadow-indigo-500/20 transition-all duration-200 hover:bg-indigo-500 hover:scale-[1.02] active:scale-[0.98]"
                  onClick={() => load({ q, status, decision, page })}
                >
                  {t('common.retry')}
                </button>
              }
            />
          </div>
        ) : items.length === 0 ? (
          <div className="p-8">
            <EmptyState
              icon={ClipboardList}
              title={t('claims.emptyTitle')}
              description={t('claims.emptyDesc')}
              action={
                <Link to="/claims/new" className="inline-flex items-center gap-2 rounded-xl bg-indigo-600 px-4 py-2.5 text-sm font-semibold text-white shadow-lg shadow-indigo-500/20 transition-all duration-200 hover:bg-indigo-500 hover:scale-[1.02] active:scale-[0.98]">
                  {t('dash.create')}
                </Link>
              }
            />
          </div>
        ) : (
          <>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[760px] text-sm">
                <thead>
                  <tr className="border-b border-slate-800/80 bg-slate-950/30 text-start text-xs uppercase tracking-wider text-slate-400">
                    <th className="px-5 py-4 font-semibold">{t('claims.thId')}</th>
                    <th className="px-5 py-4 font-semibold">{t('claims.thStatus')}</th>
                    <th className="px-5 py-4 font-semibold">{t('claims.thDecision')}</th>
                    <th className="px-5 py-4 font-semibold">{t('claims.thFraud')}</th>
                    <th className="px-5 py-4 font-semibold">{t('claims.thDocs')}</th>
                    <th className="px-5 py-4 font-semibold">{t('claims.thCreated')}</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/60">
                  {items.map((c) => (
                    <tr key={c.claim_id} className="group transition-colors duration-200 hover:bg-indigo-500/5">
                      <td className="px-5 py-4">
                        <Link
                          to={`/claims/${encodeURIComponent(c.claim_id)}`}
                          className="inline-flex items-center gap-2 font-mono text-sm font-semibold text-indigo-400 transition-colors hover:text-indigo-300"
                        >
                          {c.claim_id}
                        </Link>
                        {c.review_decision && (
                          <span
                            className="ml-2 inline-flex items-center rounded-md bg-slate-800 px-1.5 py-0.5 text-[10px] font-medium uppercase tracking-wide text-slate-400 ring-1 ring-inset ring-slate-700"
                            title={t('claims.reviewedTip', {
                              d: c.review_decision,
                              b: c.reviewed_by ?? '—',
                            })}
                          >
                            {t('claims.reviewed')}
                          </span>
                        )}
                      </td>
                      <td className="px-5 py-4">
                        <StatusBadge status={c.status} />
                      </td>
                      <td className="px-5 py-4">
                        <DecisionBadge decision={c.decision} />
                      </td>
                      <td className="px-5 py-4">
                        <FraudScoreBadge score={c.fraud_score} />
                      </td>
                      <td className="px-5 py-4 font-mono text-sm text-slate-300">
                        {c.nb_documents ?? 0}
                      </td>
                      <td className="px-5 py-4 whitespace-nowrap text-sm text-slate-400">
                        {fmtDateTime(c.created_at)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="border-t border-slate-800/60 bg-slate-950/20 px-5 py-4">
              <Pagination
                page={data?.page ?? page}
                pageSize={data?.page_size ?? PAGE_SIZE}
                total={data?.total ?? 0}
                onPageChange={setPage}
              />
            </div>
          </>
        )}
      </div>

      <div className="flex flex-wrap items-center justify-center gap-3 rounded-xl border border-slate-800/40 bg-slate-900/30 px-4 py-3 text-xs font-medium text-slate-500 backdrop-blur-sm">
        <span>{t('claims.legendPrefix')}</span>
        <span className="flex items-center gap-1.5">
          <span className="h-2 w-2 rounded-full bg-emerald-400" />
          {t('claims.legendLow')}
        </span>
        <span className="text-slate-700">·</span>
        <span className="flex items-center gap-1.5">
          <span className="h-2 w-2 rounded-full bg-amber-400" />
          {t('claims.legendMid')}
        </span>
        <span className="text-slate-700">·</span>
        <span className="flex items-center gap-1.5">
          <span className="h-2 w-2 rounded-full bg-rose-400" />
          {t('claims.legendHigh')}
        </span>
      </div>
    </div>
  );
}