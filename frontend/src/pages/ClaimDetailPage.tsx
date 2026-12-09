/**
 * Détail d'un dossier — la page la plus riche : en-tête avec jauge de fraude,
 * 8 onglets (Vue d'ensemble, Documents & OCR, Analyse images, Contrat & clauses,
 * Fraude, Décision, Preuves, Audit), actions de revue humaine et re-traitement.
 */
import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react';
import { useParams } from 'react-router-dom';
import {
  BadgeCheck,
  Bot,
  CheckCircle2,
  ClipboardList,
  FileSearch,
  FileText,
  Gavel,
  Image as ImageIcon,
  Info,
  Landmark,
  ListChecks,
  Loader2,
  MessageSquareWarning,
  Quote,
  RefreshCw,
  ScrollText,
  ShieldAlert,
  TriangleAlert,
  XCircle,
} from 'lucide-react';
import { PolarAngleAxis, RadialBar, RadialBarChart, ResponsiveContainer } from 'recharts';
import { api, ApiError } from '../api';
import type { AuditEvent, ClaimDetail, Clause, EvidenceItem } from '../types';
import { PageLoader } from '../components/Spinner';
import { Badge } from '../components/Badge';
import {
  DecisionBadge,
  FraudScoreBadge,
  RouteBadge,
  StatusBadge,
} from '../components/DecisionBadge';
import { FraudGauge } from '../components/FraudGauge';
import { EmptyState } from '../components/EmptyState';
import { Tabs } from '../components/Tabs';
import { Modal } from '../components/Modal';
import { DocImage, DocThumb } from '../components/DocPreview';
import { useToast } from '../components/Toast';
import {
  ANALYSIS_PATH_LABELS,
  DAMAGE_TYPE_LABELS,
  DECISION_LABELS,
  DOC_STATUS_LABELS,
  ERROR_STATE_LABELS,
  extractAmountEur,
  fmtBytes,
  fmtDate,
  fmtDateTime,
  fmtEur,
  fmtMs,
  fmtPercent,
  fraudScoreHex,
  REVIEW_ACTION_LABELS,
  ROUTE_LABELS,
  SEVERITY_LABELS,
  SOURCE_TYPE_LABELS,
} from '../utils';
import type { FraudFactor, ImageAnalysis, ReviewAction } from '../types';

// ================================================================= helpers
function getImageAnalysis(doc: ClaimDetail['documents'][number]): ImageAnalysis | null {
  const ia = doc.analysis?.['image_analysis'];
  return ia && typeof ia === 'object' ? (ia as ImageAnalysis) : null;
}

function isImageDoc(doc: ClaimDetail['documents'][number]): boolean {
  return doc.doc_type === 'image';
}

function numOr(v: unknown, fallback: number): number {
  return typeof v === 'number' && Number.isFinite(v) ? v : fallback;
}

function docStatusColor(status: string): 'emerald' | 'rose' | 'slate' | 'amber' {
  if (status === 'ok') return 'emerald';
  if (status === 'unreadable' || status === 'error') return 'rose';
  if (status === 'pending') return 'amber';
  return 'slate';
}

const SOURCE_TYPE_COLORS: Record<string, 'indigo' | 'emerald' | 'rose' | 'amber' | 'violet' | 'sky' | 'slate'> = {
  form: 'indigo',
  image: 'sky',
  pdf: 'violet',
  audio: 'slate',
  contract: 'emerald',
  fraud: 'rose',
};

const LEVEL_COLORS: Record<string, string> = {
  info: 'bg-sky-400',
  warning: 'bg-amber-400',
  error: 'bg-rose-500',
};

const LEVEL_BADGES: Record<string, 'sky' | 'amber' | 'rose' | 'slate'> = {
  info: 'sky',
  warning: 'amber',
  error: 'rose',
};

function JsonBlock({ value }: { value: unknown }) {
  return (
    <pre className="max-h-48 overflow-y-auto rounded-lg bg-slate-950 p-3 text-xs leading-relaxed text-slate-300">
      {JSON.stringify(value, null, 2)}
    </pre>
  );
}

// ============================================================ chips citation
interface CitationTarget {
  kind: 'evidence' | 'clause' | 'unknown';
  evidence?: EvidenceItem;
  clause?: Clause;
}

function CitationChips({
  citations,
  evidences,
  clauses,
}: {
  citations: string[];
  evidences: EvidenceItem[];
  clauses: Clause[];
}) {
  const [selected, setSelected] = useState<CitationTarget | null>(null);

  const resolve = (cit: string): CitationTarget => {
    const ev = evidences.find((e) => e.evidence_id === cit);
    if (ev) return { kind: 'evidence', evidence: ev };
    const clause = clauses.find((c) => c.clause_id === cit);
    if (clause) return { kind: 'clause', clause };
    // citation de type clause sans texte chargé
    if (/^C-\d+$/i.test(cit)) return { kind: 'unknown' };
    return { kind: 'unknown' };
  };

  return (
    <>
      <div className="flex flex-wrap gap-2">
        {citations.map((cit) => {
          const target = resolve(cit);
          const isClause = cit.startsWith('C-');
          return (
            <button
              key={cit}
              type="button"
              onClick={() => setSelected(target)}
              title="Afficher la source de cette citation"
              className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 font-mono text-xs transition ${
                isClause
                  ? 'border-violet-500/40 bg-violet-500/10 text-violet-300 hover:bg-violet-500/20'
                  : 'border-emerald-500/40 bg-emerald-500/10 text-emerald-300 hover:bg-emerald-500/20'
              }`}
            >
              {isClause ? <Landmark className="h-3 w-3" /> : <Quote className="h-3 w-3" />}
              {cit}
            </button>
          );
        })}
      </div>

      <Modal
        open={selected !== null}
        onClose={() => setSelected(null)}
        title={
          selected?.kind === 'evidence'
            ? `Preuve : ${selected.evidence?.evidence_id}`
            : selected?.kind === 'clause'
              ? `Clause : ${selected.clause?.clause_id}`
              : 'Citation'
        }
      >
        {selected?.kind === 'evidence' && selected.evidence && (
          <div className="space-y-3 text-sm">
            <div className="flex flex-wrap gap-2">
              <Badge color={SOURCE_TYPE_COLORS[selected.evidence.source_type] ?? 'slate'}>
                {SOURCE_TYPE_LABELS[selected.evidence.source_type] ?? selected.evidence.source_type}
              </Badge>
              <Badge color="slate">
                Confiance : {(selected.evidence.confidence * 100).toFixed(0)} %
              </Badge>
            </div>
            <p className="text-slate-200">{selected.evidence.claim}</p>
            <p className="text-xs text-slate-500">
              Source : <span className="font-mono">{selected.evidence.source_ref || '—'}</span>
            </p>
            {Object.keys(selected.evidence.attributes ?? {}).length > 0 && (
              <JsonBlock value={selected.evidence.attributes} />
            )}
          </div>
        )}
        {selected?.kind === 'clause' && selected.clause && (
          <div className="space-y-3 text-sm">
            <p className="font-medium text-slate-100">{selected.clause.title}</p>
            <p className="whitespace-pre-wrap text-slate-300">{selected.clause.text}</p>
          </div>
        )}
        {selected?.kind === 'unknown' && (
          <p className="text-sm text-slate-400">
            La source de cette citation n’a pas été retrouvée dans le dossier courant (preuve ou
            clause). Réexécutez le traitement pour régénérer l’EvidenceStore.
          </p>
        )}
      </Modal>
    </>
  );
}

// ================================================================ facteurs
function FraudFactors({ factors }: { factors: FraudFactor[] }) {
  if (factors.length === 0) {
    return (
      <p className="text-sm text-slate-500">
        Aucun facteur explicatif produit par le modèle pour ce dossier.
      </p>
    );
  }
  const maxImpact = Math.max(...factors.map((f) => Math.abs(f.impact)), 1);
  return (
    <ul className="space-y-3">
      {factors.map((f, i) => {
        const width = (Math.abs(f.impact) / maxImpact) * 100;
        const up = f.direction === 'up';
        return (
          <li key={`${f.feature}-${i}`}>
            <div className="mb-1 flex flex-wrap items-baseline justify-between gap-2">
              <span className="text-sm font-medium text-slate-200">{f.label}</span>
              <span
                className={`text-xs font-semibold tabular-nums ${up ? 'text-rose-300' : 'text-emerald-300'}`}
              >
                {up ? '+' : ''}
                {f.impact.toFixed(1)} pt
              </span>
            </div>
            <div className="h-2 overflow-hidden rounded-full bg-slate-800">
              <div
                className={`h-full rounded-full ${up ? 'bg-rose-500' : 'bg-emerald-500'}`}
                style={{ width: `${Math.max(3, width)}%` }}
              />
            </div>
            <p className="mt-1 text-xs text-slate-500">{f.detail}</p>
          </li>
        );
      })}
    </ul>
  );
}

// ============================================================ timeline audit
function AuditTimeline({ events }: { events: AuditEvent[] }) {
  if (events.length === 0) {
    return <p className="text-sm text-slate-500">Aucun événement d’audit pour ce dossier.</p>;
  }
  return (
    <ol className="relative space-y-4 border-l border-slate-800 pl-6">
      {events.map((ev, i) => (
        <li key={`${ev.ts}-${i}`} className="relative">
          <span
            className={`absolute -left-[31px] top-1.5 h-2.5 w-2.5 rounded-full ring-4 ring-slate-950 ${
              LEVEL_COLORS[ev.level] ?? 'bg-slate-500'
            }`}
            aria-hidden
          />
          <div className="flex flex-wrap items-center gap-2">
            <Badge color={LEVEL_BADGES[ev.level] ?? 'slate'}>
              {ev.level === 'info' ? 'Info' : ev.level === 'warning' ? 'Avertissement' : 'Erreur'}
            </Badge>
            <span className="font-mono text-sm text-slate-200">{ev.event}</span>
            <span className="text-xs text-slate-500">par {ev.actor}</span>
            <span className="ml-auto text-xs tabular-nums text-slate-500">{fmtDateTime(ev.ts)}</span>
          </div>
          {ev.payload && Object.keys(ev.payload).length > 0 && (
            <details className="mt-2">
              <summary className="cursor-pointer text-xs text-slate-400 transition hover:text-slate-200">
                Détails (payload JSON)
              </summary>
              <div className="mt-2">
                <JsonBlock value={ev.payload} />
              </div>
            </details>
          )}
        </li>
      ))}
    </ol>
  );
}

// ================================================================== page
type TabId =
  | 'overview'
  | 'documents'
  | 'images'
  | 'contract'
  | 'fraud'
  | 'decision'
  | 'evidence'
  | 'audit';

export default function ClaimDetailPage() {
  const { id } = useParams<{ id: string }>();
  const claimId = id ?? '';
  const toast = useToast();

  const [detail, setDetail] = useState<ClaimDetail | null>(null);
  const [clauses, setClauses] = useState<Clause[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [tab, setTab] = useState<TabId>('overview');

  const [processing, setProcessing] = useState(false);
  const [reviewComment, setReviewComment] = useState('');
  const [submittingReview, setSubmittingReview] = useState<ReviewAction | null>(null);

  const load = useCallback(() => {
    if (!claimId) return;
    setLoading(true);
    setError(null);
    Promise.all([api.getClaim(claimId), api.listClauses().catch(() => ({ total: 0, items: [] }))])
      .then(([d, cl]) => {
        setDetail(d);
        setClauses(cl.items);
      })
      .catch((err: unknown) => {
        const message = err instanceof ApiError ? err.message : 'Erreur inconnue';
        setError(message);
      })
      .finally(() => setLoading(false));
  }, [claimId]);

  useEffect(() => {
    load();
  }, [load]);

  const decision = detail?.decision ?? null;
  const claim = detail?.claim ?? null;
  const documents = detail?.documents ?? [];
  const evidences = detail?.evidences ?? [];
  const imageDocs = useMemo(() => documents.filter(isImageDoc), [documents]);

  // ---------------------------------------------------------- re-traitement
  const reprocess = async () => {
    if (processing) return;
    setProcessing(true);
    try {
      await api.processClaim(claimId);
      toast.push('Dossier re-traité avec succès.', 'success');
      load();
    } catch (err) {
      if (err instanceof ApiError) {
        toast.push(`Échec du re-traitement : ${err.message}`, 'error');
      } else {
        toast.push('Erreur réseau pendant le re-traitement.', 'error');
      }
      // Le statut "failed" est observable : on recharge malgré l'erreur.
      load();
    } finally {
      setProcessing(false);
    }
  };

  // -------------------------------------------------------------- revue
  const submitReview = async (action: ReviewAction) => {
    if (reviewComment.trim().length < 5) {
      toast.push('Le commentaire est obligatoire (5 caractères minimum).', 'warning');
      return;
    }
    setSubmittingReview(action);
    try {
      await api.submitReview(claimId, action, reviewComment.trim());
      toast.push(`Revue enregistrée : ${REVIEW_ACTION_LABELS[action]}.`, 'success');
      setReviewComment('');
      window.dispatchEvent(new CustomEvent('vericlaim:refresh-count'));
      load();
    } catch (err) {
      if (err instanceof ApiError) {
        toast.push(
          err.status === 403
            ? 'Action réservée aux ajusteurs (et administrateurs).'
            : `Revue refusée : ${err.message}`,
          'error',
        );
      } else {
        toast.push('Erreur réseau pendant la soumission de la revue.', 'error');
      }
    } finally {
      setSubmittingReview(null);
    }
  };

  if (loading && !detail) return <PageLoader label="Chargement du dossier…" />;

  if (error && !detail) {
    return (
      <EmptyState
        icon={TriangleAlert}
        title="Dossier indisponible"
        description={error}
        action={
          <button type="button" className="btn-primary" onClick={load}>
            Réessayer
          </button>
        }
      />
    );
  }

  if (!detail || !claim) return null;

  const score = decision?.fraud_score_100 ?? claim.fraud_score;
  const amount = extractAmountEur(decision?.justification);
  const contractEvidences = evidences.filter((e) => e.source_type === 'contract');
  const fraudEvidences = evidences.filter((e) => e.source_type === 'fraud');
  const citedClauseIds = new Set(
    (decision?.citations ?? []).filter((c) => /^C-\d+$/i.test(c)),
  );

  const TAB_ITEMS = [
    { id: 'overview' as const, label: 'Vue d’ensemble', icon: ClipboardList },
    { id: 'documents' as const, label: 'Documents & OCR', icon: FileText, count: documents.length },
    { id: 'images' as const, label: 'Analyse images', icon: ImageIcon, count: imageDocs.length },
    { id: 'contract' as const, label: 'Contrat & clauses', icon: Landmark },
    { id: 'fraud' as const, label: 'Fraude', icon: ShieldAlert },
    { id: 'decision' as const, label: 'Décision', icon: Gavel },
    { id: 'evidence' as const, label: 'Preuves', icon: ListChecks, count: evidences.length },
    { id: 'audit' as const, label: 'Audit', icon: ScrollText, count: detail.audit.length },
  ];

  return (
    <div className="space-y-6">
      {/* ------------------------------------------------------ en-tête */}
      <div className="card-plain p-4 md:p-6">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-3">
              <h1 className="font-mono text-xl font-semibold tracking-tight text-white sm:text-2xl">
                {claim.claim_id}
              </h1>
              <StatusBadge status={claim.status} />
              <DecisionBadge decision={claim.decision} />
              <RouteBadge route={claim.route} />
              <FraudScoreBadge score={score} />
            </div>
            <p className="mt-2 text-sm text-slate-400">
              Police : <span className="font-mono text-slate-300">{claim.policy_id || '—'}</span>
              {' · '}
              Créé le {fmtDateTime(claim.created_at)}
              {' · '}
              Maj {fmtDateTime(claim.updated_at)}
              {' · '}
              {claim.nb_documents ?? 0} pièce(s)
            </p>
            {claim.error_state && (
              <p className="mt-2 inline-flex items-center gap-2 rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-1.5 text-sm text-rose-300">
                <TriangleAlert className="h-4 w-4" />
                État d’erreur :{' '}
                {ERROR_STATE_LABELS[claim.error_state] ?? claim.error_state} ({claim.error_state})
              </p>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-6">
            <div className="flex items-center gap-4">
              <FraudGauge score={score} size={92} />
              <div className="space-y-1.5 text-sm">
                <p className="text-slate-400">
                  Confiance :{' '}
                  <span className="font-semibold text-slate-100">
                    {decision?.confidence != null
                      ? fmtPercent(decision.confidence)
                      : claim.confidence != null
                        ? fmtPercent(claim.confidence)
                        : '—'}
                  </span>
                </p>
                <p className="text-slate-400">
                  Traitement :{' '}
                  <span className="font-semibold text-slate-100">{fmtMs(claim.processing_ms)}</span>
                </p>
                <p className="text-slate-400">
                  Moteur :{' '}
                  <span className="font-semibold text-slate-100">
                    {decision?.engine === 'human'
                      ? 'Décision humaine'
                      : decision?.engine === 'arbiter'
                        ? 'Arbitre (arbiter)'
                        : '—'}
                  </span>
                </p>
              </div>
            </div>
            <button
              type="button"
              onClick={reprocess}
              disabled={processing}
              className="btn-secondary"
              title="Ré-exécute le pipeline complet sur ce dossier"
            >
              {processing ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" aria-hidden />
                  Traitement…
                </>
              ) : (
                <>
                  <RefreshCw className="h-4 w-4" aria-hidden />
                  Re-traiter
                </>
              )}
            </button>
          </div>
        </div>
      </div>

      {/* ------------------------------------- encart action de revue */}
      {claim.status === 'needs_human_review' && (
        <section
          className="rounded-xl border border-amber-500/50 bg-amber-500/10 p-4 md:p-5"
          aria-label="Action de revue humaine"
        >
          <div className="flex items-start gap-3">
            <MessageSquareWarning className="mt-0.5 h-5 w-5 shrink-0 text-amber-400" />
            <div className="min-w-0 flex-1">
              <h2 className="text-sm font-semibold text-amber-200">
                Ce dossier attend une décision humaine (clause C-04)
              </h2>
              <p className="mt-1 text-xs text-amber-200/80">
                Action réservée au rôle ajusteur. Un commentaire d’au moins 5 caractères est
                obligatoire et sera journalisé dans l’audit.
              </p>
              <textarea
                value={reviewComment}
                onChange={(e) => setReviewComment(e.target.value)}
                rows={3}
                placeholder="Commentaire de revue (motivation de la décision, pièce manquante demandée…)"
                className="field mt-3"
                aria-label="Commentaire de revue"
              />
              <p className="mt-1 text-xs text-amber-200/60">
                {reviewComment.trim().length < 5
                  ? 'Commentaire obligatoire : 5 caractères minimum.'
                  : `${reviewComment.trim().length} caractère(s).`}
              </p>
              <div className="mt-3 flex flex-wrap gap-2">
                <button
                  type="button"
                  onClick={() => submitReview('approve_covered')}
                  disabled={submittingReview !== null}
                  className="btn-success"
                >
                  {submittingReview === 'approve_covered' ? (
                    <Loader2 className="h-4 w-4 animate-spin" aria-hidden />
                  ) : (
                    <CheckCircle2 className="h-4 w-4" aria-hidden />
                  )}
                  Approuver la couverture
                </button>
                <button
                  type="button"
                  onClick={() => submitReview('reject_not_covered')}
                  disabled={submittingReview !== null}
                  className="btn-danger"
                >
                  {submittingReview === 'reject_not_covered' ? (
                    <Loader2 className="h-4 w-4 animate-spin" aria-hidden />
                  ) : (
                    <XCircle className="h-4 w-4" aria-hidden />
                  )}
                  Refuser la prise en charge
                </button>
                <button
                  type="button"
                  onClick={() => submitReview('request_info')}
                  disabled={submittingReview !== null}
                  className="btn-secondary border-amber-500/50 text-amber-200"
                >
                  {submittingReview === 'request_info' ? (
                    <Loader2 className="h-4 w-4 animate-spin" aria-hidden />
                  ) : (
                    <FileSearch className="h-4 w-4" aria-hidden />
                  )}
                  Demander une pièce
                </button>
              </div>
            </div>
          </div>
        </section>
      )}

      {detail.review?.decision && (
        <div className="flex flex-wrap items-center gap-2 rounded-xl border border-slate-800 bg-slate-900/40 px-4 py-3 text-sm text-slate-300">
          <BadgeCheck className="h-4 w-4 text-emerald-400" />
          Revue enregistrée :{' '}
          <strong className="text-slate-100">
            {REVIEW_ACTION_LABELS[detail.review.decision] ?? detail.review.decision}
          </strong>
          {detail.review.reviewed_by && <> par {detail.review.reviewed_by}</>}
          {detail.review.reviewed_at && <> le {fmtDateTime(detail.review.reviewed_at)}</>}
          {detail.review.comment && (
            <span className="w-full text-xs text-slate-400">« {detail.review.comment} »</span>
          )}
        </div>
      )}

      {/* ---------------------------------------------------- onglets */}
      <Tabs
        items={TAB_ITEMS.map((t) => ({ ...t }))}
        active={tab}
        onChange={(id) => setTab(id as TabId)}
        ariaLabel="Sections du dossier"
      />

      {/* ============================================== VUE D'ENSEMBLE */}
      {tab === 'overview' && (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          <section className="card" aria-label="Données déclarées">
            <h3 className="mb-4 text-sm font-semibold uppercase tracking-wide text-slate-300">
              Sinistre déclaré
            </h3>
            <dl className="space-y-2 text-sm">
              <Row label="Date de l’incident">
                {fmtDate(String(detail.form.incident?.date ?? ''))}
              </Row>
              <Row label="Lieu">{String(detail.form.incident?.location ?? '—')}</Row>
              <Row label="Description">
                {String(detail.form.incident?.description ?? '—')}
              </Row>
              <Row label="Montant déclaré">
                {fmtEur(Number(detail.form.incident?.estimated_amount_eur) || null)}
              </Row>
              <Row label="Déclaré le">{fmtDateTime(String(detail.form.declared_at ?? ''))}</Row>
            </dl>
            <h3 className="mb-3 mt-5 text-sm font-semibold uppercase tracking-wide text-slate-300">
              Police déclarée
            </h3>
            <dl className="space-y-2 text-sm">
              <Row label="Identifiant">
                <span className="font-mono">{String(detail.form.policy?.policy_id ?? '—')}</span>
              </Row>
              <Row label="Couverture">{String(detail.form.policy?.coverage ?? '—')}</Row>
              <Row label="Franchise">
                {fmtEur(Number(detail.form.policy?.deductible_eur) || null)}
              </Row>
            </dl>
          </section>

          <section className="card" aria-label="Pièces du dossier">
            <h3 className="mb-4 text-sm font-semibold uppercase tracking-wide text-slate-300">
              Pièces du dossier
            </h3>
            <ul className="space-y-3">
              {documents.map((d) => (
                <li key={d.doc_id} className="flex items-center gap-3 rounded-lg border border-slate-800 bg-slate-925 p-3">
                  {isImageDoc(d) ? (
                    <div className="h-12 w-16 shrink-0 overflow-hidden rounded">
                      <DocThumb claimId={claim.claim_id} docId={d.doc_id} alt={`Aperçu ${d.filename}`} />
                    </div>
                  ) : (
                    <div className="flex h-12 w-16 shrink-0 items-center justify-center rounded bg-slate-800">
                      <FileText className="h-5 w-5 text-slate-400" />
                    </div>
                  )}
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-sm font-medium text-slate-200">{d.filename}</p>
                    <p className="text-xs text-slate-500">
                      {d.doc_type} · {fmtBytes(d.size_bytes)}
                    </p>
                  </div>
                  <Badge color={docStatusColor(d.status)}>
                    {DOC_STATUS_LABELS[d.status] ?? d.status}
                  </Badge>
                </li>
              ))}
              {documents.length === 0 && (
                <li className="text-sm text-slate-500">Aucune pièce dans ce dossier.</li>
              )}
            </ul>
          </section>

          <section className="card" aria-label="Informations manquantes et anomalies">
            <h3 className="mb-4 text-sm font-semibold uppercase tracking-wide text-slate-300">
              Contrôle qualité de l’arbitrage
            </h3>
            <div className="space-y-4">
              <div>
                <p className="mb-2 flex items-center gap-2 text-xs font-medium uppercase tracking-wide text-slate-400">
                  <Info className="h-3.5 w-3.5" /> Informations manquantes
                </p>
                {decision?.missing_info?.length ? (
                  <ul className="list-inside list-disc space-y-1 text-sm text-amber-200">
                    {decision.missing_info.map((m, i) => (
                      <li key={i}>{m}</li>
                    ))}
                  </ul>
                ) : (
                  <p className="text-sm text-slate-500">Aucune information manquante signalée.</p>
                )}
              </div>
              <div>
                <p className="mb-2 flex items-center gap-2 text-xs font-medium uppercase tracking-wide text-slate-400">
                  <TriangleAlert className="h-3.5 w-3.5" /> Anomalies détectées
                </p>
                {decision?.anomalies?.length ? (
                  <ul className="list-inside list-disc space-y-1 text-sm text-rose-200">
                    {decision.anomalies.map((a, i) => (
                      <li key={i}>{a}</li>
                    ))}
                  </ul>
                ) : (
                  <p className="text-sm text-slate-500">Aucune anomalie détectée.</p>
                )}
              </div>
            </div>
          </section>

          <section className="card" aria-label="Politique vérifiée">
            <h3 className="mb-4 text-sm font-semibold uppercase tracking-wide text-slate-300">
              Politique vérifiée (preuves contrat)
            </h3>
            {contractEvidences.length === 0 ? (
              <p className="text-sm text-slate-500">
                Aucune preuve contractuelle dans l’EvidenceStore.
              </p>
            ) : (
              <ul className="space-y-3 text-sm">
                {contractEvidences.map((e) => (
                  <li key={e.evidence_id} className="rounded-lg border border-slate-800 bg-slate-925 p-3">
                    <p className="font-mono text-xs text-emerald-300">{e.evidence_id}</p>
                    <p className="mt-1 text-slate-200">{e.claim}</p>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </div>
      )}

      {/* ============================================ DOCUMENTS & OCR */}
      {tab === 'documents' && (
        <div className="space-y-4">
          {documents.length === 0 && (
            <EmptyState icon={FileText} title="Aucune pièce" description="Ce dossier ne contient aucune pièce." />
          )}
          {documents.map((d) => {
            const analysis = d.analysis ?? {};
            const method = analysis['extraction_method'];
            const chars = analysis['chars'];
            const estFields = analysis['estimate_fields'];
            return (
              <section key={d.doc_id} className="card" aria-label={`Document ${d.filename}`}>
                <div className="flex flex-wrap items-center gap-3">
                  {isImageDoc(d) ? (
                    <ImageIcon className="h-5 w-5 text-sky-300" />
                  ) : (
                    <FileText className="h-5 w-5 text-slate-300" />
                  )}
                  <div className="min-w-0 flex-1">
                    <p className="truncate font-mono text-sm font-medium text-slate-100">{d.filename}</p>
                    <p className="text-xs text-slate-500">
                      {d.doc_id} · {d.doc_type} · {fmtBytes(d.size_bytes)}
                    </p>
                  </div>
                  <Badge color={docStatusColor(d.status)}>
                    {DOC_STATUS_LABELS[d.status] ?? d.status}
                  </Badge>
                </div>

                <div className="mt-4 grid grid-cols-1 gap-4 md:grid-cols-3">
                  <div>
                    <p className="label">Méthode d’extraction</p>
                    <p className="text-sm text-slate-200">{method ? String(method) : '—'}</p>
                  </div>
                  <div>
                    <p className="label">Caractères extraits</p>
                    <p className="text-sm tabular-nums text-slate-200">
                      {typeof chars === 'number' ? chars.toLocaleString('fr-FR') : d.ocr_text ? d.ocr_text.length : '—'}
                    </p>
                  </div>
                  <div>
                    <p className="label">Statut OCR</p>
                    <p className="text-sm text-slate-200">
                      {d.ocr_text ? 'Texte extrait' : 'Aucun texte exploitable'}
                    </p>
                  </div>
                </div>

                {estFields != null && typeof estFields === 'object' && (
                  <div className="mt-4">
                    <p className="label">Champs de devis détectés</p>
                    <JsonBlock value={estFields} />
                  </div>
                )}

                {isImageDoc(d) && (
                  <div className="mt-4 max-w-md">
                    <p className="label">Aperçu</p>
                    <DocImage
                      claimId={claim.claim_id}
                      docId={d.doc_id}
                      alt={`Pièce ${d.filename}`}
                    />
                  </div>
                )}

                <div className="mt-4">
                  <p className="label">Texte extrait (OCR / lecture fichier)</p>
                  {d.ocr_text ? (
                    <pre className="max-h-96 overflow-y-auto whitespace-pre-wrap rounded-lg border border-slate-800 bg-slate-950 p-4 text-xs leading-relaxed text-slate-300">
                      {d.ocr_text}
                    </pre>
                  ) : (
                    <p className="text-sm text-slate-500">
                      Aucun texte n’a pu être extrait de cette pièce.
                    </p>
                  )}
                </div>
              </section>
            );
          })}
        </div>
      )}

      {/* ============================================= ANALYSE IMAGES */}
      {tab === 'images' && (
        <div className="space-y-4">
          {imageDocs.length === 0 && (
            <EmptyState
              icon={ImageIcon}
              title="Aucune image dans ce dossier"
              description="L’analyse d’images s’applique aux pièces de type image (photos ou illustrations vectorielles)."
            />
          )}
          {imageDocs.map((d) => {
            const ia = getImageAnalysis(d);
            return (
              <section key={d.doc_id} className="card" aria-label={`Analyse ${d.filename}`}>
                <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
                  <div>
                    <DocImage
                      claimId={claim.claim_id}
                      docId={d.doc_id}
                      bbox={ia?.bbox ?? null}
                      width={ia?.width}
                      height={ia?.height}
                      alt={`Image analysée ${d.filename}`}
                    />
                    {ia?.bbox && ia?.width && ia?.height && (
                      <p className="mt-2 text-xs text-slate-500">
                        Zone de dommage détectée (bbox{' '}
                        <span className="font-mono">
                          [{ia.bbox.map((n) => Math.round(n)).join(', ')}]
                        </span>{' '}
                        px) — affichée en rouge.
                      </p>
                    )}
                  </div>
                  <div className="space-y-4">
                    <div className="flex flex-wrap items-center gap-2">
                      <h3 className="font-mono text-sm font-medium text-slate-100">{d.filename}</h3>
                      <Badge
                        color={ia?.damage_detected ? 'rose' : 'emerald'}
                        title={`Verdict de l'agent image`}
                      >
                        {ia?.damage_detected ? 'Dommage détecté' : 'Aucun dommage'}
                      </Badge>
                      {ia?.analysis_path && (
                        <Badge color="slate" title="Chemin d’analyse">
                          {ANALYSIS_PATH_LABELS[ia.analysis_path] ?? ia.analysis_path}
                        </Badge>
                      )}
                    </div>
                    <dl className="grid grid-cols-2 gap-x-4 gap-y-2 text-sm">
                      <Detail label="Zone" value={ia?.zone_label ?? 'non localisée'} />
                      <Detail
                        label="Gravité"
                        value={SEVERITY_LABELS[ia?.severity ?? ''] ?? ia?.severity ?? '—'}
                      />
                      <Detail
                        label="Type de dommage"
                        value={
                          ia?.damage_type
                            ? DAMAGE_TYPE_LABELS[ia.damage_type] ?? ia.damage_type
                            : '—'
                        }
                      />
                      <Detail
                        label="Confiance"
                        value={
                          ia?.confidence != null ? fmtPercent(numOr(ia.confidence, 0)) : '—'
                        }
                      />
                      {ia?.damage_type_confidence != null && (
                        <Detail
                          label="Confiance type"
                          value={fmtPercent(numOr(ia.damage_type_confidence, 0))}
                        />
                      )}
                      {ia?.severity_confidence != null && (
                        <Detail
                          label="Confiance gravité"
                          value={fmtPercent(numOr(ia.severity_confidence, 0))}
                        />
                      )}
                      {ia?.damage_extent_ratio != null && (
                        <Detail
                          label="Étendue relative"
                          value={`${(numOr(ia.damage_extent_ratio, 0) * 100).toFixed(2)} %`}
                        />
                      )}
                      <Detail label="Dimensions" value={ia?.width && ia?.height ? `${ia.width} × ${ia.height} px` : '—'} />
                    </dl>
                    {ia?.limitation && (
                      <p className="rounded-lg border border-amber-500/40 bg-amber-500/10 p-3 text-xs text-amber-200">
                        {ia.limitation}
                      </p>
                    )}
                    {ia?.severity_basis && (
                      <p className="text-xs text-slate-500">Base de gravité : {ia.severity_basis}</p>
                    )}
                  </div>
                </div>
              </section>
            );
          })}
        </div>
      )}

      {/* =========================================== CONTRAT & CLAUSES */}
      {tab === 'contract' && (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          <section className="card" aria-label="Preuves contractuelles">
            <h3 className="mb-4 text-sm font-semibold uppercase tracking-wide text-slate-300">
              Preuves contractuelles
            </h3>
            {contractEvidences.length === 0 ? (
              <p className="text-sm text-slate-500">Aucune preuve de type contrat.</p>
            ) : (
              <ul className="space-y-3">
                {contractEvidences.map((e) => {
                  const clauseId = String(e.attributes?.['clause_id'] ?? '');
                  const clause = clauses.find((c) => c.clause_id === clauseId);
                  const clauseIds = Array.isArray(e.attributes?.['clause_ids'])
                    ? (e.attributes['clause_ids'] as string[])
                    : [];
                  return (
                    <li key={e.evidence_id} className="rounded-lg border border-slate-800 bg-slate-925 p-3">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-mono text-xs text-emerald-300">{e.evidence_id}</span>
                        {clauseId && <Badge color="violet">{clauseId}</Badge>}
                        {clauseIds.length > 0 && (
                          <Badge color="violet">{clauseIds.join(', ')}</Badge>
                        )}
                      </div>
                      <p className="mt-2 text-sm text-slate-200">{e.claim}</p>
                      {clause && (
                        <p className="mt-2 border-l-2 border-violet-500/60 pl-3 text-xs italic text-slate-400">
                          « {clause.text} »
                        </p>
                      )}
                      <p className="mt-2 text-xs text-slate-500">
                        Source : <span className="font-mono">{e.source_ref || '—'}</span> ·
                        Pertinence : {fmtPercent(e.confidence)}
                      </p>
                    </li>
                  );
                })}
              </ul>
            )}
          </section>

          <section className="card" aria-label="Clauses du contrat">
            <h3 className="mb-4 text-sm font-semibold uppercase tracking-wide text-slate-300">
              Clauses du contrat ({clauses.length})
            </h3>
            {clauses.length === 0 ? (
              <p className="text-sm text-slate-500">
                Les clauses n’ont pas pu être chargées (contrat indisponible côté backend).
              </p>
            ) : (
              <div className="max-h-96 overflow-y-auto pr-1">
                <table className="w-full text-sm">
                  <thead className="sticky top-0 bg-slate-900">
                    <tr className="border-b border-slate-800 text-left text-xs uppercase tracking-wide text-slate-500">
                      <th className="py-2 pr-2 font-medium">Clause</th>
                      <th className="py-2 pr-2 font-medium">Titre</th>
                      <th className="py-2 font-medium">Citée</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/70">
                    {clauses.map((c) => {
                      const cited = citedClauseIds.has(c.clause_id);
                      return (
                        <tr key={c.clause_id} className={cited ? 'bg-violet-500/5' : ''}>
                          <td className="py-2 pr-2 font-mono text-xs text-violet-300">
                            {c.clause_id}
                          </td>
                          <td className="py-2 pr-2">
                            <p className="text-slate-200">{c.title}</p>
                            <p className="mt-1 line-clamp-2 text-xs text-slate-500">{c.text}</p>
                          </td>
                          <td className="py-2">
                            {cited ? (
                              <Badge color="violet">Citée</Badge>
                            ) : (
                              <span className="text-xs text-slate-600">—</span>
                            )}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </div>
      )}

      {/* ===================================================== FRAUDE */}
      {tab === 'fraud' && (
        <div className="space-y-4">
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
            {/* Jauge Recharts */}
            <section className="card flex flex-col items-center justify-center" aria-label="Score de risque">
              <h3 className="mb-2 text-sm font-semibold uppercase tracking-wide text-slate-300">
                Score de risque
              </h3>
              <div className="relative mx-auto aspect-square w-full max-w-[240px]">
                <div className="absolute inset-0">
                  <ResponsiveContainer width="100%" height="100%">
                    <RadialBarChart
                      data={[{ score: score ?? 0 }]}
                      innerRadius="68%"
                      outerRadius="100%"
                      startAngle={210}
                      endAngle={-30}
                    >
                      <PolarAngleAxis type="number" domain={[0, 100]} tick={false} axisLine={false} />
                      <RadialBar
                        dataKey="score"
                        cornerRadius={10}
                        isAnimationActive={false}
                        background={{ fill: '#1e293b' }}
                        fill={fraudScoreHex(score)}
                      />
                    </RadialBarChart>
                  </ResponsiveContainer>
                </div>
                {/* Marqueur du seuil de revue humaine (45) sur l'arc 240° */}
                <div className="pointer-events-none absolute inset-0" aria-hidden>
                  <div
                    className="absolute left-1/2 top-1/2 w-[3px] rounded-full bg-slate-100/90"
                    style={{
                      height: '15%',
                      transform: 'translate(-50%, 0) rotate(168deg)',
                      transformOrigin: 'top center',
                    }}
                  />
                </div>
                <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center pt-4">
                  <span className="text-3xl font-bold tabular-nums text-slate-50">
                    {score === null || score === undefined ? '—' : score.toFixed(1)}
                  </span>
                  <span className="text-xs text-slate-500">/ 100</span>
                </div>
              </div>
              <p className="mt-2 flex items-center gap-2 text-xs text-slate-400">
                <span className="inline-block h-2 w-3 rounded-sm bg-slate-100" aria-hidden />
                Seuil de revue humaine : 45
              </p>
              <FraudScoreBadge score={score} />
            </section>

            {/* Signaux */}
            <section className="card" aria-label="Signaux de fraude">
              <h3 className="mb-3 text-sm font-semibold uppercase tracking-wide text-slate-300">
                Signaux (règles métier)
              </h3>
              {decision?.fraud_signals?.length ? (
                <ul className="space-y-2">
                  {decision.fraud_signals.map((s, i) => (
                    <li key={i} className="flex items-start gap-2 rounded-lg border border-slate-800 bg-slate-925 p-3 text-sm text-slate-200">
                      <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" />
                      {s}
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-sm text-slate-500">
                  Aucun signal par règle pour ce dossier — le score reflète uniquement le modèle
                  tabulaire.
                </p>
              )}
            </section>

            {/* Sous-scores */}
            <section className="card" aria-label="Décomposition du score">
              <h3 className="mb-3 text-sm font-semibold uppercase tracking-wide text-slate-300">
                Décomposition du score
              </h3>
              <dl className="space-y-3 text-sm">
                <div className="flex items-center justify-between gap-2">
                  <dt className="text-slate-400">Score global (fusionné)</dt>
                  <dd className="font-semibold tabular-nums text-slate-100">
                    {score != null ? score.toFixed(1) : '—'}
                  </dd>
                </div>
                {fraudEvidences.slice(0, 4).map((e) => {
                  const ruleScore = Number(e.attributes?.['rule_score']);
                  return Number.isFinite(ruleScore) ? (
                    <div key={e.evidence_id} className="flex items-center justify-between gap-2">
                      <dt className="text-slate-400">Sous-score règles</dt>
                      <dd className="font-semibold tabular-nums text-slate-100">
                        {(ruleScore * 100).toFixed(1)}
                      </dd>
                    </div>
                  ) : null;
                })}
                <div className="flex items-center justify-between gap-2">
                  <dt className="text-slate-400">Preuves de fraude journalisées</dt>
                  <dd className="font-semibold tabular-nums text-slate-100">
                    {fraudEvidences.length}
                  </dd>
                </div>
              </dl>
              <p className="mt-4 text-xs text-slate-500">
                La probabilité ML calibrée et le sous-score par règles sont fusionnés par l’agent de
                fraude ; les facteurs explicatifs sont listés ci-dessous.
              </p>
            </section>
          </div>

          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            <section className="card" aria-label="Facteurs explicatifs">
              <h3 className="mb-4 text-sm font-semibold uppercase tracking-wide text-slate-300">
                Facteurs ML explicatifs
              </h3>
              <FraudFactors factors={decision?.fraud_factors ?? []} />
            </section>

            <div className="space-y-4">
              {fraudEvidences.length > 0 && (
                <section className="card" aria-label="Preuves de fraude">
                  <h3 className="mb-3 text-sm font-semibold uppercase tracking-wide text-slate-300">
                    Preuves de fraude (EvidenceStore)
                  </h3>
                  <ul className="space-y-2">
                    {fraudEvidences.map((e) => {
                      const severity = String(e.attributes?.['severity'] ?? '');
                      const code = String(e.attributes?.['code'] ?? '');
                      return (
                        <li key={e.evidence_id} className="rounded-lg border border-slate-800 bg-slate-925 p-3 text-sm">
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="font-mono text-xs text-rose-300">{e.evidence_id}</span>
                            {code && <Badge color="rose">{code}</Badge>}
                            {severity && (
                              <Badge color={severity === 'high' ? 'rose' : severity === 'medium' ? 'amber' : 'slate'}>
                                {severity === 'high' ? 'Sévère' : severity === 'medium' ? 'Moyen' : 'Faible'}
                              </Badge>
                            )}
                          </div>
                          <p className="mt-2 text-slate-200">{e.claim}</p>
                        </li>
                      );
                    })}
                  </ul>
                </section>
              )}

              {/* Encart pédagogique fixe */}
              <section
                className="rounded-xl border border-indigo-500/40 bg-indigo-500/10 p-4"
                aria-label="Rappel pédagogique"
              >
                <div className="flex items-start gap-3">
                  <Bot className="mt-0.5 h-5 w-5 shrink-0 text-indigo-400" />
                  <p className="text-sm leading-relaxed text-indigo-100">
                    <strong>Un score de risque n’est jamais une preuve de fraude.</strong> Un score
                    ≥ 45 déclenche systématiquement une revue humaine (clause C-04). L’arbitre ne
                    voit jamais les pièces brutes : il ne raisonne que sur l’EvidenceStore sourcé.
                  </p>
                </div>
              </section>
            </div>
          </div>
        </div>
      )}

      {/* =================================================== DÉCISION */}
      {tab === 'decision' && (
        <div className="space-y-4">
          {!decision ? (
            <EmptyState
              icon={Gavel}
              title="Aucune décision enregistrée"
              description={
                claim.status === 'failed'
                  ? 'Le pipeline a échoué avant l’arbitrage. Corrigez les pièces puis re-traitez le dossier.'
                  : 'Le dossier n’a pas encore été arbitré.'
              }
              action={
                <button type="button" className="btn-primary" onClick={reprocess} disabled={processing}>
                  Re-traiter le dossier
                </button>
              }
            />
          ) : (
            <>
              <section className="card" aria-label="Décision finale">
                <div className="flex flex-wrap items-center gap-4">
                  <span
                    className={`rounded-xl px-5 py-3 text-2xl font-bold tracking-tight ${
                      decision.decision === 'COVERED'
                        ? 'bg-emerald-500/15 text-emerald-300'
                        : decision.decision === 'NOT_COVERED'
                          ? 'bg-rose-500/15 text-rose-300'
                          : 'bg-amber-500/15 text-amber-300'
                    }`}
                  >
                    {DECISION_LABELS[decision.decision] ?? decision.decision}
                  </span>
                  <div className="space-y-1 text-sm">
                    <p className="text-slate-400">
                      Routage : <span className="text-slate-100">{ROUTE_LABELS[decision.route ?? ''] ?? decision.route}</span>
                    </p>
                    <p className="text-slate-400">
                      Moteur :{' '}
                      <span className="text-slate-100">
                        {decision.engine === 'human' ? 'Décision humaine' : 'Arbitre déterministe (arbiter)'}
                      </span>
                    </p>
                    <p className="text-slate-400">
                      Montant éligible :{' '}
                      <span className="font-semibold text-slate-100">{fmtEur(amount)}</span>
                    </p>
                    <p className="text-slate-400">
                      Confiance :{' '}
                      <span className="font-semibold text-slate-100">
                        {decision.confidence != null ? fmtPercent(decision.confidence) : '—'}
                      </span>
                    </p>
                  </div>
                  <div className="ml-auto">
                    <Badge color={decision.engine === 'human' ? 'amber' : 'indigo'}>
                      {decision.engine === 'human' ? (
                        <>
                          <BadgeCheck className="h-3 w-3" /> human
                        </>
                      ) : (
                        <>
                          <Bot className="h-3 w-3" /> arbiter
                        </>
                      )}
                    </Badge>
                  </div>
                </div>
                {claim.error_state && (
                  <p className="mt-4 rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-sm text-rose-300">
                    <strong>État d’erreur :</strong>{' '}
                    {ERROR_STATE_LABELS[claim.error_state] ?? claim.error_state} ({claim.error_state})
                  </p>
                )}
              </section>

              <section className="card" aria-label="Citations">
                <h3 className="mb-3 flex items-center gap-2 text-sm font-semibold uppercase tracking-wide text-slate-300">
                  <Quote className="h-4 w-4 text-indigo-400" />
                  Citations ({decision.citations.length}) — cliquez pour inspecter la source
                </h3>
                {decision.citations.length === 0 ? (
                  <p className="text-sm text-slate-500">Aucune citation rattachée.</p>
                ) : (
                  <CitationChips citations={decision.citations} evidences={evidences} clauses={clauses} />
                )}
              </section>

              <section className="card" aria-label="Justification">
                <h3 className="mb-3 text-sm font-semibold uppercase tracking-wide text-slate-300">
                  Justification complète
                </h3>
                <p className="whitespace-pre-wrap text-sm leading-relaxed text-slate-200">
                  {decision.justification || '—'}
                </p>
              </section>

              <section className="card" aria-label="Projet de lettre">
                <h3 className="mb-3 flex items-center gap-2 text-sm font-semibold uppercase tracking-wide text-slate-300">
                  <ScrollText className="h-4 w-4 text-indigo-400" />
                  Projet de lettre à l’assuré
                </h3>
                {decision.letter ? (
                  <pre className="max-h-96 overflow-y-auto whitespace-pre-wrap rounded-lg border border-indigo-500/30 bg-slate-950 p-4 text-sm leading-relaxed text-slate-200">
                    {decision.letter}
                  </pre>
                ) : (
                  <p className="text-sm text-slate-500">Aucun projet de lettre généré.</p>
                )}
                <p className="mt-2 text-xs text-slate-500">
                  Généré le {fmtDateTime(decision.created_at)}
                </p>
              </section>
            </>
          )}
        </div>
      )}

      {/* =================================================== PREUVES */}
      {tab === 'evidence' && (
        <section className="card-plain overflow-hidden" aria-label="EvidenceStore">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 px-4 py-3">
            <h3 className="text-sm font-semibold uppercase tracking-wide text-slate-300">
              EvidenceStore — {evidences.length} preuve(s)
            </h3>
            <p className="text-xs text-slate-500">
              Traçabilité exigée : chaque affirmation sourcée par le pipeline.
            </p>
          </div>
          {evidences.length === 0 ? (
            <div className="p-6">
              <EmptyState
                icon={ListChecks}
                title="Aucune preuve"
                description="L’EvidenceStore est vide. Re-traitez le dossier pour régénérer les preuves."
              />
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[820px] text-sm">
                <thead>
                  <tr className="border-b border-slate-800 text-left text-xs uppercase tracking-wide text-slate-500">
                    <th className="px-4 py-3 font-medium">ID preuve</th>
                    <th className="px-4 py-3 font-medium">Type</th>
                    <th className="px-4 py-3 font-medium">Affirmation</th>
                    <th className="px-4 py-3 font-medium">Confiance</th>
                    <th className="px-4 py-3 font-medium">Référence source</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/70">
                  {evidences.map((e) => (
                    <tr key={e.evidence_id} className="align-top transition hover:bg-slate-800/40">
                      <td className="px-4 py-3 font-mono text-xs text-indigo-300">{e.evidence_id}</td>
                      <td className="px-4 py-3">
                        <Badge color={SOURCE_TYPE_COLORS[e.source_type] ?? 'slate'}>
                          {SOURCE_TYPE_LABELS[e.source_type] ?? e.source_type}
                        </Badge>
                      </td>
                      <td className="max-w-md px-4 py-3 text-slate-200">{e.claim}</td>
                      <td className="px-4 py-3">
                        <div className="flex items-center gap-2">
                          <div className="h-1.5 w-20 overflow-hidden rounded-full bg-slate-800">
                            <div
                              className={`h-full rounded-full ${
                                e.confidence >= 0.8
                                  ? 'bg-emerald-500'
                                  : e.confidence >= 0.6
                                    ? 'bg-amber-500'
                                    : 'bg-rose-500'
                              }`}
                              style={{ width: `${Math.round(e.confidence * 100)}%` }}
                            />
                          </div>
                          <span className="text-xs tabular-nums text-slate-300">
                            {(e.confidence * 100).toFixed(0)} %
                          </span>
                        </div>
                      </td>
                      <td className="px-4 py-3 font-mono text-xs text-slate-500">
                        {e.source_ref || '—'}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}

      {/* ===================================================== AUDIT */}
      {tab === 'audit' && (
        <section className="card" aria-label="Journal d’audit du dossier">
          <h3 className="mb-5 text-sm font-semibold uppercase tracking-wide text-slate-300">
            Journal d’audit du dossier ({detail.audit.length} événements)
          </h3>
          <AuditTimeline events={detail.audit} />
        </section>
      )}
    </div>
  );
}

// ------------------------------------------------------------ sous-vues
function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-slate-800/60 pb-2">
      <dt className="text-xs uppercase tracking-wide text-slate-500">{label}</dt>
      <dd className="text-right text-slate-200">{children}</dd>
    </div>
  );
}

function Detail({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <dt className="text-xs uppercase tracking-wide text-slate-500">{label}</dt>
      <dd className="mt-0.5 text-sm text-slate-200">{value}</dd>
    </div>
  );
}
