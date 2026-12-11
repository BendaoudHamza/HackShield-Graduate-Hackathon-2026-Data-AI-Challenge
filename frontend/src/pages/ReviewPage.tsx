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
  approve_covered: { 
    titleKey: 'detail.approve', 
    icon: CheckCircle2, 
    cls: 'inline-flex items-center gap-2 rounded-xl bg-emerald-600 px-4 py-2.5 text-sm font-semibold text-white shadow-lg shadow-emerald-500/20 transition-all duration-200 hover:bg-emerald-500 hover:scale-[1.02] active:scale-[0.98] disabled:opacity-60 disabled:hover:scale-100' 
  },
  reject_not_covered: { 
    titleKey: 'detail.reject', 
    icon: XCircle, 
    cls: 'inline-flex items-center gap-2 rounded-xl bg-rose-600 px-4 py-2.5 text-sm font-semibold text-white shadow-lg shadow-rose-500/20 transition-all duration-200 hover:bg-rose-500 hover:scale-[1.02] active:scale-[0.98] disabled:opacity-60 disabled:hover:scale-100' 
  },
  request_info: { 
    titleKey: 'detail.requestInfo', 
    icon: FileSearch, 
    cls: 'inline-flex items-center gap-2 rounded-xl border border-slate-700 bg-slate-800/50 px-4 py-2.5 text-sm font-semibold text-slate-200 shadow-sm transition-all duration-200 hover:bg-slate-700/50 hover:scale-[1.02] active:scale-[0.98] disabled:opacity-60 disabled:hover:scale-100' 
  },
};

export default function ReviewPage() {
  const toast = useToast();
  const { t } = useI18n();
  const [items, setItems] = useState<QueueItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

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
              // détail indisponible
            }
          }),
        );
      })
      .catch((err: unknown) => {
        const message = err instanceof ApiError ? err.message : t('common.unknownError');
        setError(message);
      })
      .finally(() => setLoading(false));
  }, [t]);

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
          <button 
            type="button" 
            className="inline-flex items-center gap-2 rounded-xl bg-indigo-600 px-4 py-2.5 text-sm font-semibold text-white shadow-lg shadow-indigo-500/20 transition-all duration-200 hover:bg-indigo-500 hover:scale-[1.02] active:scale-[0.98]" 
            onClick={load}
          >
            {t('common.retry')}
          </button>
        }
      />
    );
  }

  return (
    <div className="space-y-8">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-3xl font-bold tracking-tight bg-gradient-to-r from-white via-slate-200 to-slate-400 bg-clip-text ">
            {t('review.title')}
          </h1>
          <p className="mt-1 text-sm font-medium text-slate-400">
            {items.length === 0 ? t('review.none') : t('review.count', { n: items.length })}
          </p>
        </div>
        <button 
          type="button" 
          onClick={load} 
          className="inline-flex items-center gap-2 rounded-xl border border-slate-700/50 bg-slate-800/50 px-4 py-2.5 text-sm font-semibold text-slate-200 shadow-sm transition-all duration-200 hover:bg-slate-700/50 hover:scale-[1.02] active:scale-[0.98] disabled:opacity-50 disabled:hover:scale-100" 
          disabled={loading}
        >
          <RefreshCw className={`h-4 w-4 ${loading ? 'animate-spin' : ''}`} aria-hidden />
          {t('common.refresh')}
        </button>
      </div>

      {items.length === 0 ? (
        <div className="rounded-2xl border border-slate-800/60 bg-slate-900/50 p-12 shadow-xl shadow-black/20 backdrop-blur-xl">
          <EmptyState
            icon={Inbox}
            title={t('review.emptyTitle')}
            description={t('review.emptyDesc')}
            action={
              <Link to="/claims" className="inline-flex items-center gap-2 rounded-xl border border-slate-700 bg-slate-800/50 px-4 py-2.5 text-sm font-semibold text-slate-200 shadow-sm transition-all duration-200 hover:bg-slate-700/50 hover:scale-[1.02] active:scale-[0.98]">
                {t('review.seeAll')}
              </Link>
            }
          />
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-6 xl:grid-cols-2">
          {items.map(({ claim, anomalies, fraudSignals, detailLoaded }) => (
            <article
              key={claim.claim_id}
              className="group relative overflow-hidden rounded-2xl border border-slate-800/60 bg-slate-900/50 p-6 shadow-xl shadow-black/20 backdrop-blur-xl transition-all duration-300 hover:border-slate-700/60 hover:bg-slate-900/70"
              aria-label={t('review.queueAria', { id: claim.claim_id })}
            >
              <header className="mb-5 flex flex-wrap items-center gap-3 border-b border-slate-800/60 pb-5">
                <Link
                  to={`/claims/${encodeURIComponent(claim.claim_id)}`}
                  className="inline-flex items-center rounded-md bg-indigo-500/10 px-2.5 py-1 font-mono text-sm font-semibold text-indigo-400 ring-1 ring-inset ring-indigo-500/20 transition-colors hover:bg-indigo-500/20"
                >
                  {claim.claim_id}
                </Link>
                <DecisionBadge decision={claim.decision} />
                <RouteBadge route={claim.route} />
                <FraudScoreBadge score={claim.fraud_score} />
                <span className="ms-auto flex items-center gap-1.5 text-xs font-medium text-slate-500">
                  <MessageSquare className="h-3.5 w-3.5" />
                  {fmtDateTime(claim.created_at)}
                </span>
              </header>

              <div className="mb-5 grid grid-cols-2 gap-4 rounded-xl bg-slate-950/40 p-4 sm:grid-cols-4">
                <div>
                  <p className="text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                    {t('common.status')}
                  </p>
                  <p className="mt-1 text-sm font-medium text-slate-200">
                    {claim.status === 'processing' ? t('review.inProcessing') : t('review.inReview')}
                  </p>
                </div>
                <div>
                  <p className="text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                    {t('common.confidence')}
                  </p>
                  <p className="mt-1 text-sm font-medium tabular-nums text-slate-200">
                    {claim.confidence != null ? `${(claim.confidence * 100).toFixed(0)} %` : '—'}
                  </p>
                </div>
                <div>
                  <p className="text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                    {t('common.latency')}
                  </p>
                  <p className="mt-1 text-sm font-medium tabular-nums text-slate-200">
                    {fmtMs(claim.processing_ms)}
                  </p>
                </div>
                <div>
                  <p className="text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                    {t('claims.thDocs')}
                  </p>
                  <p className="mt-1 text-sm font-medium tabular-nums text-slate-200">
                    {claim.nb_documents ?? 0}
                  </p>
                </div>
              </div>

              <div className="mb-6">
                <p className="mb-3 flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-slate-400">
                  <TriangleAlert className="h-4 w-4 text-amber-400" />
                  {t('review.signals')}
                </p>
                {anomalies.length > 0 || fraudSignals.length > 0 ? (
                  <ul className="space-y-2">
                    {anomalies.map((a, i) => (
                      <li key={`a-${i}`} className="flex items-start gap-2.5 text-sm font-medium text-rose-200">
                        <XCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" />
                        <span>{a}</span>
                      </li>
                    ))}
                    {fraudSignals.slice(0, 3).map((s, i) => (
                      <li key={`s-${i}`} className="flex items-start gap-2.5 text-sm font-medium text-amber-200">
                        <MessageSquare className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" />
                        <span>{s}</span>
                      </li>
                    ))}
                  </ul>
                ) : detailLoaded ? (
                  <p className="text-sm font-medium text-slate-500">{t('review.noSignals')}</p>
                ) : (
                  <p className="flex items-center gap-2 text-sm font-medium text-slate-600">
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    {t('review.loadingSignals')}
                  </p>
                )}
              </div>

              <div className="flex flex-wrap gap-3 border-t border-slate-800/60 pt-5">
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
                <Link 
                  to={`/claims/${encodeURIComponent(claim.claim_id)}`} 
                  className="ms-auto inline-flex items-center gap-2 rounded-xl border border-slate-700 bg-slate-800/30 px-4 py-2.5 text-sm font-semibold text-slate-300 transition-all duration-200 hover:bg-slate-800 hover:text-white"
                >
                  <ClipboardList className="h-4 w-4" aria-hidden />
                  {t('review.fullClaim')}
                </Link>
              </div>
            </article>
          ))}
        </div>
      )}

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
            <button 
              type="button" 
              className="inline-flex items-center gap-2 rounded-xl border border-slate-700 bg-slate-800/50 px-4 py-2.5 text-sm font-semibold text-slate-200 transition-all duration-200 hover:bg-slate-700/50 hover:scale-[1.02] active:scale-[0.98]" 
              onClick={() => setModalOpen(false)}
            >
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
        <div className="space-y-4">
          {modalClaim && (
            <div className="flex flex-wrap items-center gap-3 rounded-xl bg-slate-950/50 p-3 text-sm">
              <DecisionBadge decision={modalClaim.decision} />
              <FraudScoreBadge score={modalClaim.fraud_score} />
              <span className="text-slate-500">
                {t('common.scoreLabel')}
                <span dir="ltr" className="ml-1 font-mono font-semibold text-slate-300">
                  {modalClaim.fraud_score != null ? `${modalClaim.fraud_score.toFixed(1)}/100` : '—'}
                </span>
              </span>
            </div>
          )}
          <div>
            <label htmlFor="review-comment" className="mb-1.5 block text-xs font-semibold uppercase tracking-wider text-slate-400">
              {t('review.commentLabel')}
            </label>
            <textarea
              id="review-comment"
              value={comment}
              onChange={(e) => setComment(e.target.value)}
              rows={4}
              placeholder={t('review.commentPh')}
              className="w-full rounded-xl border border-slate-700/50 bg-slate-950/50 px-3 py-2.5 text-sm text-slate-200 placeholder-slate-500 outline-none transition-all duration-200 focus:border-indigo-500/50 focus:bg-slate-950/80 focus:ring-2 focus:ring-indigo-500/20"
            />
          </div>
          <p className={`text-xs font-medium ${comment.trim().length < 5 ? 'text-amber-400' : 'text-emerald-400'}`}>
            {comment.trim().length < 5
              ? t('review.charsLeft', { n: 5 - comment.trim().length })
              : t('review.charsOk')}
          </p>
        </div>
      </Modal>
    </div>
  );
}