/** Liste des dossiers : recherche, filtres statut/décision, pagination, badges — i18n + RTL. */
import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { ClipboardList, FilePlus2, Search, TriangleAlert } from 'lucide-react';
import { api, ApiError } from '../api';
import type { ClaimListResponse, ClaimOut } from '../types';
import { PageLoader } from '../components/Spinner';
import { DecisionBadge, FraudScoreBadge } from '../components/DecisionBadge';
import { StatusBadge } from '../components/DecisionBadge';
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
    // eslint-disable-next-line react-hooks/exhaustive-deps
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
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-100">{t('claims.title')}</h1>
          <p className="mt-1 text-sm text-slate-400">
            {data
              ? t('claims.total', { n: data.total.toLocaleString('fr-FR') })
              : t('claims.loadingCount')}
          </p>
        </div>
        <Link to="/claims/new" className="btn-primary">
          <FilePlus2 className="h-4 w-4" />
          {t('claims.new')}
        </Link>
      </div>

      {/* Filtres */}
      <div className="card-plain grid grid-cols-1 gap-3 p-4 sm:grid-cols-2 lg:grid-cols-4">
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
            className="field ps-9"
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
            className="field"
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
            className="field"
          >
            <option value="">{t('claims.allDecisions')}</option>
            <option value="COVERED">{labels.decision('COVERED')}</option>
            <option value="NOT_COVERED">{labels.decision('NOT_COVERED')}</option>
            <option value="HUMAN_REVIEW">{labels.decision('HUMAN_REVIEW')}</option>
          </select>
        </div>
      </div>

      {/* Tableau */}
      <div className="card-plain overflow-hidden">
        {loading && !data ? (
          <PageLoader label={t('claims.loading')} />
        ) : error && !data ? (
          <div className="p-6">
            <EmptyState
              icon={TriangleAlert}
              title={t('claims.loadFail')}
              description={error}
              action={
                <button
                  type="button"
                  className="btn-primary"
                  onClick={() => load({ q, status, decision, page })}
                >
                  {t('common.retry')}
                </button>
              }
            />
          </div>
        ) : items.length === 0 ? (
          <div className="p-6">
            <EmptyState
              icon={ClipboardList}
              title={t('claims.emptyTitle')}
              description={t('claims.emptyDesc')}
              action={
                <Link to="/claims/new" className="btn-primary">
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
                  <tr className="border-b border-slate-800 text-start text-xs uppercase tracking-wide text-slate-500">
                    <th className="px-4 py-3 font-medium">{t('claims.thId')}</th>
                    <th className="px-4 py-3 font-medium">{t('claims.thStatus')}</th>
                    <th className="px-4 py-3 font-medium">{t('claims.thDecision')}</th>
                    <th className="px-4 py-3 font-medium">{t('claims.thFraud')}</th>
                    <th className="px-4 py-3 font-medium">{t('claims.thDocs')}</th>
                    <th className="px-4 py-3 font-medium">{t('claims.thCreated')}</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/70">
                  {items.map((c) => (
                    <tr key={c.claim_id} className="transition hover:bg-slate-800/40">
                      <td className="px-4 py-3">
                        <Link
                          to={`/claims/${encodeURIComponent(c.claim_id)}`}
                          className="font-mono font-medium text-indigo-300 hover:text-indigo-200 hover:underline"
                        >
                          {c.claim_id}
                        </Link>
                        {c.review_decision && (
                          <span
                            className="ms-2 text-xs text-slate-500"
                            title={t('claims.reviewedTip', {
                              d: c.review_decision,
                              b: c.reviewed_by ?? '—',
                            })}
                          >
                            {t('claims.reviewed')}
                          </span>
                        )}
                      </td>
                      <td className="px-4 py-3">
                        <StatusBadge status={c.status} />
                      </td>
                      <td className="px-4 py-3">
                        <DecisionBadge decision={c.decision} />
                      </td>
                      <td className="px-4 py-3">
                        <FraudScoreBadge score={c.fraud_score} />
                      </td>
                      <td className="px-4 py-3 tabular-nums text-slate-300">
                        {c.nb_documents ?? 0}
                      </td>
                      <td className="px-4 py-3 text-slate-400">{fmtDateTime(c.created_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="border-t border-slate-800 px-4">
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

      <p className="text-xs text-slate-500">
        {t('claims.legendPrefix')}
        <span className="text-emerald-400">{t('claims.legendLow')}</span> ·{' '}
        <span className="text-amber-400">{t('claims.legendMid')}</span> ·{' '}
        <span className="text-rose-400">{t('claims.legendHigh')}</span>.
      </p>
    </div>
  );
}
