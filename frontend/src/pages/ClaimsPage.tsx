/** Liste des dossiers : recherche, filtres statut/décision, pagination, badges. */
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
import { decisionLabel, fmtDateTime, STATUS_LABELS } from '../utils';
import { useToast } from '../components/Toast';

const PAGE_SIZE = 10;

export default function ClaimsPage() {
  const toast = useToast();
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
        const message = err instanceof ApiError ? err.message : 'Erreur inconnue';
        setError(message);
        toast.push(`Chargement impossible : ${message}`, 'error');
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
          <h1 className="text-2xl font-semibold tracking-tight text-white">Dossiers</h1>
          <p className="mt-1 text-sm text-slate-400">
            {data ? `${data.total.toLocaleString('fr-FR')} dossier(s) au total` : 'Chargement…'}
          </p>
        </div>
        <Link to="/claims/new" className="btn-primary">
          <FilePlus2 className="h-4 w-4" />
          Nouveau dossier
        </Link>
      </div>

      {/* Filtres */}
      <div className="card-plain grid grid-cols-1 gap-3 p-4 sm:grid-cols-2 lg:grid-cols-4">
        <div className="relative sm:col-span-2">
          <label htmlFor="claim-search" className="sr-only">
            Rechercher un dossier
          </label>
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-500" />
          <input
            id="claim-search"
            type="search"
            value={qInput}
            onChange={(e) => onSearchInput(e.target.value)}
            placeholder="Rechercher par identifiant (ex. CLM-…)"
            className="field pl-9"
          />
        </div>
        <div>
          <label htmlFor="filter-status" className="sr-only">
            Filtrer par statut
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
            <option value="">Tous les statuts</option>
            {Object.entries(STATUS_LABELS).map(([code, label]) => (
              <option key={code} value={code}>
                {label}
              </option>
            ))}
          </select>
        </div>
        <div>
          <label htmlFor="filter-decision" className="sr-only">
            Filtrer par décision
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
            <option value="">Toutes les décisions</option>
            <option value="COVERED">{decisionLabel('COVERED')}</option>
            <option value="NOT_COVERED">{decisionLabel('NOT_COVERED')}</option>
            <option value="HUMAN_REVIEW">{decisionLabel('HUMAN_REVIEW')}</option>
          </select>
        </div>
      </div>

      {/* Tableau */}
      <div className="card-plain overflow-hidden">
        {loading && !data ? (
          <PageLoader label="Chargement des dossiers…" />
        ) : error && !data ? (
          <div className="p-6">
            <EmptyState
              icon={TriangleAlert}
              title="Impossible de charger les dossiers"
              description={error}
              action={
                <button
                  type="button"
                  className="btn-primary"
                  onClick={() => load({ q, status, decision, page })}
                >
                  Réessayer
                </button>
              }
            />
          </div>
        ) : items.length === 0 ? (
          <div className="p-6">
            <EmptyState
              icon={ClipboardList}
              title="Aucun dossier trouvé"
              description="Aucun dossier ne correspond à ces critères. Modifiez la recherche ou créez un nouveau dossier."
              action={
                <Link to="/claims/new" className="btn-primary">
                  Créer un dossier
                </Link>
              }
            />
          </div>
        ) : (
          <>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[760px] text-sm">
                <thead>
                  <tr className="border-b border-slate-800 text-left text-xs uppercase tracking-wide text-slate-500">
                    <th className="px-4 py-3 font-medium">Identifiant</th>
                    <th className="px-4 py-3 font-medium">Statut</th>
                    <th className="px-4 py-3 font-medium">Décision</th>
                    <th className="px-4 py-3 font-medium">Score fraude</th>
                    <th className="px-4 py-3 font-medium">Pièces</th>
                    <th className="px-4 py-3 font-medium">Créé le</th>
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
                            className="ml-2 text-xs text-slate-500"
                            title={`Revue : ${c.review_decision} par ${c.reviewed_by ?? '—'}`}
                          >
                            (revu)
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
        Légende des scores : <span className="text-emerald-400">0–29 risque faible</span> ·{' '}
        <span className="text-amber-400">30–44 risque modéré</span> ·{' '}
        <span className="text-rose-400">≥45 risque élevé → revue humaine (clause C-04)</span>.
      </p>
    </div>
  );
}
