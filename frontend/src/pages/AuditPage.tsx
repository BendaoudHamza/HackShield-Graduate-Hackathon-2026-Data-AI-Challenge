/** Journal d'audit global : filtres, table paginée, payload JSON repliable. */
import { useCallback, useEffect, useState } from 'react';
import { History, RefreshCw, TriangleAlert } from 'lucide-react';
import { api, ApiError } from '../api';
import type { AuditEvent } from '../types';
import { PageLoader } from '../components/Spinner';
import { Badge } from '../components/Badge';
import { EmptyState } from '../components/EmptyState';
import { Pagination } from '../components/Pagination';
import { fmtDateTime, LEVEL_LABELS } from '../utils';
import { useToast } from '../components/Toast';

const PAGE_SIZE = 20;

export default function AuditPage() {
  const toast = useToast();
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
          const message = err instanceof ApiError ? err.message : 'Erreur inconnue';
          setError(message);
          toast.push(`Chargement du journal impossible : ${message}`, 'error');
        })
        .finally(() => setLoading(false));
    },
    [toast],
  );

  useEffect(() => {
    load({ claimId: claimIdFilter, level: levelFilter });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [claimIdFilter, levelFilter]);

  const totalPages = Math.max(1, Math.ceil(events.length / PAGE_SIZE));
  const pageItems = events.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-white">Journal d’audit</h1>
          <p className="mt-1 text-sm text-slate-400">
            Traçabilité complète : chaque étape du pipeline et chaque action humaine sont journalisées.
          </p>
        </div>
        <button
          type="button"
          className="btn-secondary"
          onClick={() => load({ claimId: claimIdFilter, level: levelFilter })}
          disabled={loading}
        >
          <RefreshCw className={`h-4 w-4 ${loading ? 'animate-spin' : ''}`} aria-hidden />
          Rafraîchir
        </button>
      </div>

      {/* Filtres */}
      <div className="card-plain grid grid-cols-1 gap-3 p-4 sm:grid-cols-3">
        <div className="sm:col-span-2">
          <label htmlFor="audit-claim" className="label">
            Identifiant du dossier
          </label>
          <input
            id="audit-claim"
            type="search"
            value={claimIdFilter}
            onChange={(e) => {
              setPage(1);
              setClaimIdFilter(e.target.value);
            }}
            placeholder="ex. CLM-DEMO-001 (vide = tous les dossiers)"
            className="field"
          />
        </div>
        <div>
          <label htmlFor="audit-level" className="label">
            Niveau
          </label>
          <select
            id="audit-level"
            value={levelFilter}
            onChange={(e) => {
              setPage(1);
              setLevelFilter(e.target.value);
            }}
            className="field"
          >
            <option value="">Tous les niveaux</option>
            {Object.entries(LEVEL_LABELS).map(([code, label]) => (
              <option key={code} value={code}>
                {label}
              </option>
            ))}
          </select>
        </div>
      </div>

      {/* Table */}
      <div className="card-plain overflow-hidden">
        {loading && events.length === 0 ? (
          <PageLoader label="Chargement du journal…" />
        ) : error && events.length === 0 ? (
          <div className="p-6">
            <EmptyState
              icon={TriangleAlert}
              title="Journal indisponible"
              description={error}
              action={
                <button
                  type="button"
                  className="btn-primary"
                  onClick={() => load({ claimId: claimIdFilter, level: levelFilter })}
                >
                  Réessayer
                </button>
              }
            />
          </div>
        ) : events.length === 0 ? (
          <div className="p-6">
            <EmptyState
              icon={History}
              title="Aucun événement"
              description="Aucun événement d’audit ne correspond à ces filtres."
            />
          </div>
        ) : (
          <>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[860px] text-sm">
                <thead>
                  <tr className="border-b border-slate-800 text-left text-xs uppercase tracking-wide text-slate-500">
                    <th className="px-4 py-3 font-medium">Horodatage</th>
                    <th className="px-4 py-3 font-medium">Dossier</th>
                    <th className="px-4 py-3 font-medium">Acteur</th>
                    <th className="px-4 py-3 font-medium">Événement</th>
                    <th className="px-4 py-3 font-medium">Niveau</th>
                    <th className="px-4 py-3 font-medium">Détails</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/70">
                  {pageItems.map((ev, i) => (
                    <tr key={`${ev.ts}-${i}`} className="align-top transition hover:bg-slate-800/40">
                      <td className="whitespace-nowrap px-4 py-3 text-slate-400">
                        {fmtDateTime(ev.ts)}
                      </td>
                      <td className="px-4 py-3 font-mono text-xs text-indigo-300">
                        {ev.claim_id ?? '—'}
                      </td>
                      <td className="px-4 py-3 text-slate-300">{ev.actor}</td>
                      <td className="px-4 py-3 font-mono text-xs text-slate-100">{ev.event}</td>
                      <td className="px-4 py-3">
                        <Badge
                          color={
                            ev.level === 'error' ? 'rose' : ev.level === 'warning' ? 'amber' : 'sky'
                          }
                        >
                          {LEVEL_LABELS[ev.level] ?? ev.level}
                        </Badge>
                      </td>
                      <td className="px-4 py-3">
                        {ev.payload && Object.keys(ev.payload).length > 0 ? (
                          <details>
                            <summary className="cursor-pointer text-xs text-slate-400 transition hover:text-slate-200">
                              Payload JSON ({Object.keys(ev.payload).length} champ(s))
                            </summary>
                            <pre className="mt-2 max-h-56 overflow-y-auto rounded-lg bg-slate-950 p-3 text-xs text-slate-300">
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
            <div className="border-t border-slate-800 px-4">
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

      <p className="text-xs text-slate-500">
        Le journal conserve jusqu’à 200 événements récents par requête (limite backend : 1000).
        Les niveaux « Avertissement » et « Erreur » signalent les incidents du pipeline (pièce
        illisible, violation de schéma, échec d’extraction…).
      </p>
    </div>
  );
}
