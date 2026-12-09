/**
 * Portail de revue humaine : file d'attente des dossiers à traiter,
 * actions rapides (approuver / refuser / demander pièce) avec modal commentaire — i18n + RTL.
 */
import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  CheckCircle2,
  ClipboardList,
  FileSearch,
  Inbox,
  Loader2,
  MessageSquare,
  RefreshCw,
  TriangleAlert,
  XCircle,
} from 'lucide-react';
import { api, ApiError } from '../api';
import type { ClaimOut, DecisionOut, ReviewAction } from '../types';
import { PageLoader } from '../components/Spinner';
import { DecisionBadge, FraudScoreBadge, RouteBadge } from '../components/DecisionBadge';
import { EmptyState } from '../components/EmptyState';
import { Modal } from '../components/Modal';
import { useToast } from '../components/Toast';
import { fmtDateTime, fmtMs } from '../utils';
import { useI18n } from '../i18n';

interface QueueItem {
  claim: ClaimOut;
  anomalies: string[];
  fraudSignals: string[];
  detailLoaded: boolean;
}

const ACTION_CONF: Record<ReviewAction, { titleKey: string; icon: typeof CheckCircle2; cls: string }> = {
  approve_covered: { titleKey: 'detail.approve', icon: CheckCircle2, cls: 'btn-success' },
  reject_not_covered: { titleKey: 'detail.reject', icon: XCircle, cls: 'btn-danger' },
  request_info: { titleKey: 'detail.requestInfo', icon: FileSearch, cls: 'btn-secondary' },
};

export default function ReviewPage() {
  const toast = useToast();
  const { t } = useI18n();
  const [items, setItems] = useState<QueueItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Modal d'action
  const [modalOpen, setModalOpen] = useState(false);
  const [modalClaim, setModalClaim] = useState<ClaimOut | null>(null);
  const [modalAction, setModalAction] = useState<ReviewAction>('approve_covered');
  const [comment, setComment] = useState('');
  const [submitting, setSubmitting] = useState(false);

  const load = useCallback(() => {
    setLoading(true);
    setError(null);
    api
      .getReviewQueue()
      .then(async (queue) => {
        // Charge les anomalies via le détail de chaque dossier (best effort)
        const enriched: QueueItem[] = queue.items.map((claim) => ({
          claim,
          anomalies: [],
          fraudSignals: [],
          detailLoaded: false,
        }));
        setItems(enriched);
        await Promise.all(
          queue.items.slice(0, 12).map(async (claim) => {
            try {
              const detail = await api.getClaim(claim.claim_id);
              const decision = detail.decision as DecisionOut | null;
              setItems((prev) =>
                prev.map((it) =>
                  it.claim.claim_id === claim.claim_id
                    ? {
                        ...it,
                        anomalies: decision?.anomalies ?? [],
                        fraudSignals: decision?.fraud_signals ?? [],
                        detailLoaded: true,
                      }
                    : it,
                ),
              );
            } catch {
              // détail indisponible : carte affichée sans anomalies
            }
          }),
        );
      })
      .catch((err: unknown) => {
        const message = err instanceof ApiError ? err.message : t('common.unknownError');
        setError(message);
      })
      .finally(() => setLoading(false));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const openAction = (claim: ClaimOut, action: ReviewAction) => {
    setModalClaim(claim);
    setModalAction(action);
    setComment('');
    setModalOpen(true);
  };

  const confirmAction = async () => {
    if (!modalClaim) return;
    if (comment.trim().length < 5) {
      toast.push(t('detail.commentRequired'), 'warning');
      return;
    }
    setSubmitting(true);
    try {
      await api.submitReview(modalClaim.claim_id, modalAction, comment.trim());
      toast.push(
        t('review.actionDone', {
          id: modalClaim.claim_id,
          a: t(ACTION_CONF[modalAction].titleKey),
        }),
        'success',
      );
      setModalOpen(false);
      setModalClaim(null);
      window.dispatchEvent(new CustomEvent('vericlaim:refresh-count'));
      load();
    } catch (err) {
      if (err instanceof ApiError) {
        toast.push(t('review.rejected', { m: err.message }), 'error');
      } else {
        toast.push(t('review.network'), 'error');
      }
    } finally {
      setSubmitting(false);
    }
  };

  if (loading && items.length === 0) return <PageLoader label={t('review.loading')} />;

  if (error && items.length === 0) {
    return (
      <EmptyState
        icon={TriangleAlert}
        title={t('review.unavailable')}
        description={error}
        action={
          <button type="button" className="btn-primary" onClick={load}>
            {t('common.retry')}
          </button>
        }
      />
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-100">{t('review.title')}</h1>
          <p className="mt-1 text-sm text-slate-400">
            {items.length === 0 ? t('review.none') : t('review.count', { n: items.length })}
          </p>
        </div>
        <button type="button" onClick={load} className="btn-secondary" disabled={loading}>
          <RefreshCw className={`h-4 w-4 ${loading ? 'animate-spin' : ''}`} aria-hidden />
          {t('common.refresh')}
        </button>
      </div>

      {items.length === 0 ? (
        <EmptyState
          icon={Inbox}
          title={t('review.emptyTitle')}
          description={t('review.emptyDesc')}
          action={
            <Link to="/claims" className="btn-secondary">
              {t('review.seeAll')}
            </Link>
          }
        />
      ) : (
        <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
          {items.map(({ claim, anomalies, fraudSignals, detailLoaded }) => (
            <article
              key={claim.claim_id}
              className="card-plain flex flex-col gap-4 p-4 md:p-5"
              aria-label={t('review.queueAria', { id: claim.claim_id })}
            >
              <header className="flex flex-wrap items-center gap-2">
                <Link
                  to={`/claims/${encodeURIComponent(claim.claim_id)}`}
                  className="font-mono text-base font-semibold text-indigo-300 hover:text-indigo-200 hover:underline"
                >
                  {claim.claim_id}
                </Link>
                <DecisionBadge decision={claim.decision} />
                <RouteBadge route={claim.route} />
                <FraudScoreBadge score={claim.fraud_score} />
                <span className="ms-auto text-xs text-slate-500">
                  {fmtDateTime(claim.created_at)}
                </span>
              </header>

              <div className="grid grid-cols-2 gap-3 text-sm sm:grid-cols-4">
                <div>
                  <p className="text-xs uppercase tracking-wide text-slate-500">
                    {t('common.status')}
                  </p>
                  <p className="mt-0.5 text-slate-200">
                    {claim.status === 'processing' ? t('review.inProcessing') : t('review.inReview')}
                  </p>
                </div>
                <div>
                  <p className="text-xs uppercase tracking-wide text-slate-500">
                    {t('common.confidence')}
                  </p>
                  <p className="mt-0.5 tabular-nums text-slate-200">
                    {claim.confidence != null ? `${(claim.confidence * 100).toFixed(0)} %` : '—'}
                  </p>
                </div>
                <div>
                  <p className="text-xs uppercase tracking-wide text-slate-500">
                    {t('common.latency')}
                  </p>
                  <p className="mt-0.5 tabular-nums text-slate-200">{fmtMs(claim.processing_ms)}</p>
                </div>
                <div>
                  <p className="text-xs uppercase tracking-wide text-slate-500">
                    {t('claims.thDocs')}
                  </p>
                  <p className="mt-0.5 tabular-nums text-slate-200">{claim.nb_documents ?? 0}</p>
                </div>
              </div>

              {/* Contradictions */}
              <div>
                <p className="mb-2 flex items-center gap-1.5 text-xs font-medium uppercase tracking-wide text-slate-400">
                  <TriangleAlert className="h-3.5 w-3.5 text-amber-400" />
                  {t('review.signals')}
                </p>
                {anomalies.length > 0 || fraudSignals.length > 0 ? (
                  <ul className="space-y-1.5">
                    {anomalies.map((a, i) => (
                      <li key={`a-${i}`} className="flex items-start gap-2 text-sm text-rose-200">
                        <XCircle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-rose-400" />
                        {a}
                      </li>
                    ))}
                    {fraudSignals.slice(0, 3).map((s, i) => (
                      <li key={`s-${i}`} className="flex items-start gap-2 text-sm text-amber-200">
                        <MessageSquare className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-400" />
                        {s}
                      </li>
                    ))}
                  </ul>
                ) : detailLoaded ? (
                  <p className="text-sm text-slate-500">{t('review.noSignals')}</p>
                ) : (
                  <p className="text-sm text-slate-600">{t('review.loadingSignals')}</p>
                )}
              </div>

              {/* Actions rapides */}
              <div className="mt-auto flex flex-wrap gap-2 border-t border-slate-800 pt-4">
                {(Object.keys(ACTION_CONF) as ReviewAction[]).map((action) => {
                  const conf = ACTION_CONF[action];
                  const Icon = conf.icon;
                  return (
                    <button
                      key={action}
                      type="button"
                      onClick={() => openAction(claim, action)}
                      className={conf.cls}
                      disabled={claim.status === 'processing' && action !== 'request_info'}
                      title={
                        claim.status === 'processing' ? t('review.pipelineBusy') : t(conf.titleKey)
                      }
                    >
                      <Icon className="h-4 w-4" aria-hidden />
                      {t(conf.titleKey)}
                    </button>
                  );
                })}
                <Link to={`/claims/${encodeURIComponent(claim.claim_id)}`} className="btn-secondary ms-auto">
                  <ClipboardList className="h-4 w-4" aria-hidden />
                  {t('review.fullClaim')}
                </Link>
              </div>
            </article>
          ))}
        </div>
      )}

      {/* Modal d'action avec commentaire obligatoire */}
      <Modal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        title={
          modalClaim
            ? `${t(ACTION_CONF[modalAction].titleKey)} — ${modalClaim.claim_id}`
            : t('review.modalReview')
        }
        footer={
          <>
            <button type="button" className="btn-secondary" onClick={() => setModalOpen(false)}>
              {t('common.cancel')}
            </button>
            <button
              type="button"
              className={ACTION_CONF[modalAction].cls}
              onClick={confirmAction}
              disabled={submitting || comment.trim().length < 5}
            >
              {submitting ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" aria-hidden />
                  {t('review.saving')}
                </>
              ) : (
                t('common.confirm')
              )}
            </button>
          </>
        }
      >
        <div className="space-y-3">
          {modalClaim && (
            <div className="flex flex-wrap items-center gap-2 text-sm">
              <DecisionBadge decision={modalClaim.decision} />
              <FraudScoreBadge score={modalClaim.fraud_score} />
              <span className="text-slate-500">
                {t('common.scoreLabel')}
                <span dir="ltr" className="tabular-nums">
                  {modalClaim.fraud_score != null ? `${modalClaim.fraud_score.toFixed(1)}/100` : '—'}
                </span>
              </span>
            </div>
          )}
          <label htmlFor="review-comment" className="label">
            {t('review.commentLabel')}
          </label>
          <textarea
            id="review-comment"
            value={comment}
            onChange={(e) => setComment(e.target.value)}
            rows={4}
            placeholder={t('review.commentPh')}
            className="field"
          />
          <p className="text-xs text-slate-500">
            {comment.trim().length < 5
              ? t('review.charsLeft', { n: 5 - comment.trim().length })
              : t('review.charsOk')}
          </p>
        </div>
      </Modal>
    </div>
  );
}
