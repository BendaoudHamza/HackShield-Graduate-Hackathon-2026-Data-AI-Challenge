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
  extractAmountEur,
  fmtBytes,
  fmtDate,
  fmtDateTime,
  fmtEur,
  fmtMs,
  fmtPercent,
  fraudScoreHex,
} from '../utils';
import { useI18n, useLabels } from '../i18n';
import { useChartTheme } from '../theme';
import type { FraudFactor, ImageAnalysis, ReviewAction } from '../types';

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
    <pre className="max-h-64 overflow-y-auto rounded-xl border border-slate-800/60 bg-slate-950/60 p-4 text-xs font-mono leading-relaxed text-slate-300 backdrop-blur-sm">
      {JSON.stringify(value, null, 2)}
    </pre>
  );
}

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
  const { t } = useI18n();
  const labels = useLabels();
  const [selected, setSelected] = useState<CitationTarget | null>(null);

  const resolve = (cit: string): CitationTarget => {
    const ev = evidences.find((e) => e.evidence_id === cit);
    if (ev) return { kind: 'evidence', evidence: ev };
    const clause = clauses.find((c) => c.clause_id === cit);
    if (clause) return { kind: 'clause', clause };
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
              title={t('detail.citShowTip')}
              className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 font-mono text-xs font-medium transition-all duration-200 ${
                isClause
                  ? 'border-violet-500/40 bg-violet-500/10 text-violet-300 hover:bg-violet-500/20 hover:border-violet-500/60'
                  : 'border-emerald-500/40 bg-emerald-500/10 text-emerald-300 hover:bg-emerald-500/20 hover:border-emerald-500/60'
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
            ? t('detail.citEvidence', { id: selected.evidence?.evidence_id ?? '' })
            : selected?.kind === 'clause'
              ? t('detail.citClause', { id: selected.clause?.clause_id ?? '' })
              : t('detail.citUnknown')
        }
      >
        {selected?.kind === 'evidence' && selected.evidence && (
          <div className="space-y-4 text-sm">
            <div className="flex flex-wrap gap-2">
              <Badge color={SOURCE_TYPE_COLORS[selected.evidence.source_type] ?? 'slate'}>
                {labels.source(selected.evidence.source_type)}
              </Badge>
              <Badge color="slate">
                {t('detail.citConfidence', {
                  p: `${(selected.evidence.confidence * 100).toFixed(0)} %`,
                })}
              </Badge>
            </div>
            <p className="text-base font-medium text-slate-100">{selected.evidence.claim}</p>
            <p className="text-xs text-slate-500">
              {t('common.sourceLabel')}
              <span className="ml-1 font-mono text-slate-300">{selected.evidence.source_ref || '—'}</span>
            </p>
            {Object.keys(selected.evidence.attributes ?? {}).length > 0 && (
              <JsonBlock value={selected.evidence.attributes} />
            )}
          </div>
        )}
        {selected?.kind === 'clause' && selected.clause && (
          <div className="space-y-4 text-sm">
            <p className="text-base font-semibold text-slate-100">{selected.clause.title}</p>
            <p className="whitespace-pre-wrap rounded-xl bg-slate-950/50 p-4 text-slate-300 ring-1 ring-inset ring-slate-800">
              {selected.clause.text}
            </p>
          </div>
        )}
        {selected?.kind === 'unknown' && (
          <p className="text-sm text-slate-400">{t('detail.citUnknownText')}</p>
        )}
      </Modal>
    </>
  );
}

function FraudFactors({ factors }: { factors: FraudFactor[] }) {
  const { t } = useI18n();
  if (factors.length === 0) {
    return <p className="text-sm text-slate-500">{t('detail.fraudNoFactors')}</p>;
  }
  const maxImpact = Math.max(...factors.map((f) => Math.abs(f.impact)), 1);
  return (
    <ul className="space-y-4">
      {factors.map((f, i) => {
        const width = (Math.abs(f.impact) / maxImpact) * 100;
        const up = f.direction === 'up';
        return (
          <li key={`${f.feature}-${i}`}>
            <div className="mb-1.5 flex flex-wrap items-baseline justify-between gap-2">
              <span className="text-sm font-medium text-slate-200">{f.label}</span>
              <span
                className={`text-xs font-bold tabular-nums ${up ? 'text-rose-400' : 'text-emerald-400'}`}
              >
                {up ? '+' : ''}
                {f.impact.toFixed(1)} pt
              </span>
            </div>
            <div className="h-2.5 overflow-hidden rounded-full bg-slate-800/80">
              <div
                className={`h-full rounded-full transition-all duration-500 ${up ? 'bg-rose-500' : 'bg-emerald-500'}`}
                style={{ width: `${Math.max(4, width)}%` }}
              />
            </div>
            <p className="mt-1.5 text-xs text-slate-500">{f.detail}</p>
          </li>
        );
      })}
    </ul>
  );
}

function AuditTimeline({ events }: { events: AuditEvent[] }) {
  const { t } = useI18n();
  const labels = useLabels();
  if (events.length === 0) {
    return <p className="text-sm text-slate-500">{t('detail.auditNone')}</p>;
  }
  return (
    <ol className="relative space-y-6 border-s border-slate-800 ps-6">
      {events.map((ev, i) => (
        <li key={`${ev.ts}-${i}`} className="relative">
          <span
            className={`absolute -start-[31px] top-1.5 h-3 w-3 rounded-full ring-4 ring-slate-950 ${
              LEVEL_COLORS[ev.level] ?? 'bg-slate-500'
            }`}
            aria-hidden
          />
          <div className="flex flex-wrap items-center gap-3 rounded-xl bg-slate-950/30 p-3 ring-1 ring-inset ring-slate-800/50">
            <Badge color={LEVEL_BADGES[ev.level] ?? 'slate'}>{labels.level(ev.level)}</Badge>
            <span className="font-mono text-sm font-medium text-slate-200">{ev.event}</span>
            <span className="text-xs text-slate-500">{t('detail.auditBy', { a: ev.actor })}</span>
            <span className="ms-auto text-xs font-medium tabular-nums text-slate-500">
              {fmtDateTime(ev.ts)}
            </span>
          </div>
          {ev.payload && Object.keys(ev.payload).length > 0 && (
            <details className="mt-3 group">
              <summary className="cursor-pointer text-xs font-medium text-slate-400 transition-colors hover:text-indigo-400 flex items-center gap-1.5">
                <svg className="h-3 w-3 transition-transform group-open:rotate-90" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 5l7 7-7 7" />
                </svg>
                {t('detail.auditPayload')}
              </summary>
              <div className="mt-3">
                <JsonBlock value={ev.payload} />
              </div>
            </details>
          )}
        </li>
      ))}
    </ol>
  );
}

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
  const { t } = useI18n();
  const labels = useLabels();
  const chart = useChartTheme();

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
        const message = err instanceof ApiError ? err.message : t('common.unknownError');
        setError(message);
      })
      .finally(() => setLoading(false));
  }, [claimId, t]);

  useEffect(() => {
    load();
  }, [load]);

  const decision = detail?.decision ?? null;
  const claim = detail?.claim ?? null;
  const documents = detail?.documents ?? [];
  const evidences = detail?.evidences ?? [];
  const imageDocs = useMemo(() => documents.filter(isImageDoc), [documents]);

  const reprocess = async () => {
    if (processing) return;
    setProcessing(true);
    try {
      await api.processClaim(claimId);
      toast.push(t('detail.reprocessedOk'), 'success');
      load();
    } catch (err) {
      if (err instanceof ApiError) {
        toast.push(t('detail.reprocessFail', { m: err.message }), 'error');
      } else {
        toast.push(t('detail.reprocessNetwork'), 'error');
      }
      load();
    } finally {
      setProcessing(false);
    }
  };

  const submitReview = async (action: ReviewAction) => {
    if (reviewComment.trim().length < 5) {
      toast.push(t('detail.commentRequired'), 'warning');
      return;
    }
    setSubmittingReview(action);
    try {
      await api.submitReview(claimId, action, reviewComment.trim());
      toast.push(t('detail.reviewSaved', { a: labels.reviewAction(action) }), 'success');
      setReviewComment('');
      window.dispatchEvent(new CustomEvent('vericlaim:refresh-count'));
      load();
    } catch (err) {
      if (err instanceof ApiError) {
        toast.push(
          err.status === 403
            ? t('detail.forbidden')
            : t('detail.reviewRejected', { m: err.message }),
          'error',
        );
      } else {
        toast.push(t('detail.reviewNetwork'), 'error');
      }
    } finally {
      setSubmittingReview(null);
    }
  };

  if (loading && !detail) return <PageLoader label={t('detail.loading')} />;

  if (error && !detail) {
    return (
      <EmptyState
        icon={TriangleAlert}
        title={t('detail.unavailable')}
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

  if (!detail || !claim) return null;

  const score = decision?.fraud_score_100 ?? claim.fraud_score;
  const amount = extractAmountEur(decision?.justification);
  const contractEvidences = evidences.filter((e) => e.source_type === 'contract');
  const fraudEvidences = evidences.filter((e) => e.source_type === 'fraud');
  const citedClauseIds = new Set(
    (decision?.citations ?? []).filter((c) => /^C-\d+$/i.test(c)),
  );

  const TAB_ITEMS = [
    { id: 'overview' as const, label: t('detail.tabOverview'), icon: ClipboardList },
    { id: 'documents' as const, label: t('detail.tabDocuments'), icon: FileText, count: documents.length },
    { id: 'images' as const, label: t('detail.tabImages'), icon: ImageIcon, count: imageDocs.length },
    { id: 'contract' as const, label: t('detail.tabContract'), icon: Landmark },
    { id: 'fraud' as const, label: t('detail.tabFraud'), icon: ShieldAlert },
    { id: 'decision' as const, label: t('detail.tabDecision'), icon: Gavel },
    { id: 'evidence' as const, label: t('detail.tabEvidence'), icon: ListChecks, count: evidences.length },
    { id: 'audit' as const, label: t('detail.tabAudit'), icon: ScrollText, count: detail.audit.length },
  ];

  return (
    <div className="space-y-8">
      <div className="rounded-2xl border border-slate-800/60 bg-slate-900/50 p-6 shadow-xl shadow-black/20 backdrop-blur-xl">
        <div className="flex flex-col xl:flex-row xl:items-start justify-between gap-6">
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-3">
              <h1 className="font-mono text-2xl font-bold tracking-tight text-white sm:text-3xl">
                {claim.claim_id}
              </h1>
              <StatusBadge status={claim.status} />
              <DecisionBadge decision={claim.decision} />
              <RouteBadge route={claim.route} />
              <FraudScoreBadge score={score} />
            </div>
            <p className="mt-3 text-sm font-medium text-slate-400">
              {t('detail.policy')}{' '}
              <span className="font-mono text-slate-300">{claim.policy_id || '—'}</span>
              <span className="mx-2 text-slate-700">·</span>
              {t('detail.createdOn', { d: fmtDateTime(claim.created_at) })}
              <span className="mx-2 text-slate-700">·</span>
              {t('detail.updatedOn', { d: fmtDateTime(claim.updated_at) })}
              <span className="mx-2 text-slate-700">·</span>
              {t('detail.docsCount', { n: claim.nb_documents ?? 0 })}
            </p>
            {claim.error_state && (
              <div className="mt-3 inline-flex items-center gap-2 rounded-xl border border-rose-500/30 bg-rose-500/10 px-3 py-1.5 text-sm font-medium text-rose-300">
                <TriangleAlert className="h-4 w-4" />
                {t('detail.errorStateLabel')}{' '}
                {labels.errState(claim.error_state)} ({claim.error_state})
              </div>
            )}
          </div>

          <div className="flex flex-col sm:flex-row items-center gap-6 rounded-xl bg-slate-950/40 p-4 ring-1 ring-inset ring-slate-800/50">
            <FraudGauge score={score} size={80} />
            <div className="space-y-2 text-sm">
              <p className="text-slate-400">
                {t('detail.confidence')}{' '}
                <span className="font-semibold text-slate-100">
                  {decision?.confidence != null
                    ? fmtPercent(decision.confidence)
                    : claim.confidence != null
                      ? fmtPercent(claim.confidence)
                      : '—'}
                </span>
              </p>
              <p className="text-slate-400">
                {t('detail.processing')}{' '}
                <span className="font-semibold text-slate-100">{fmtMs(claim.processing_ms)}</span>
              </p>
              <p className="text-slate-400">
                {t('detail.engine')}{' '}
                <span className="font-semibold text-slate-100">
                  {decision?.engine === 'human'
                    ? t('detail.engineHuman')
                    : decision?.engine === 'arbiter'
                      ? t('detail.engineArbiter')
                      : '—'}
                </span>
              </p>
            </div>
            <button
              type="button"
              onClick={reprocess}
              disabled={processing}
              className="inline-flex items-center gap-2 rounded-xl border border-slate-700 bg-slate-800/50 px-4 py-2.5 text-sm font-semibold text-slate-200 shadow-sm transition-all duration-200 hover:bg-slate-700/50 hover:scale-[1.02] active:scale-[0.98] disabled:opacity-50 disabled:hover:scale-100"
              title={t('detail.reprocessTip')}
            >
              {processing ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" aria-hidden />
                  {t('detail.reprocessing')}
                </>
              ) : (
                <>
                  <RefreshCw className="h-4 w-4" aria-hidden />
                  {t('detail.reprocess')}
                </>
              )}
            </button>
          </div>
        </div>
      </div>

      {claim.status === 'needs_human_review' && (
        <section
          className="rounded-2xl border border-amber-500/30 bg-amber-500/10 p-6 shadow-lg shadow-amber-900/10 backdrop-blur-xl"
          aria-label={t('detail.reviewPendingTitle')}
        >
          <div className="flex flex-col gap-4">
            <div className="flex items-start gap-3">
              <MessageSquareWarning className="mt-0.5 h-5 w-5 shrink-0 text-amber-400" />
              <div className="min-w-0 flex-1">
                <h2 className="text-base font-semibold text-amber-200">
                  {t('detail.reviewPendingTitle')}
                </h2>
                <p className="mt-1 text-sm text-amber-200/70">{t('detail.reviewPendingDesc')}</p>
              </div>
            </div>
            <div>
              <textarea
                value={reviewComment}
                onChange={(e) => setReviewComment(e.target.value)}
                rows={3}
                placeholder={t('detail.reviewPh')}
                className="w-full rounded-xl border border-amber-500/30 bg-slate-950/50 px-4 py-3 text-sm text-slate-200 placeholder-amber-200/40 outline-none transition-all duration-200 focus:border-amber-500/60 focus:bg-slate-950/80 focus:ring-2 focus:ring-amber-500/20"
                aria-label={t('detail.reviewAria')}
              />
              <p className="mt-1.5 text-xs font-medium text-amber-200/60">
                {reviewComment.trim().length < 5
                  ? t('detail.commentMin')
                  : t('detail.commentCount', { n: reviewComment.trim().length })}
              </p>
            </div>
            <div className="flex flex-wrap gap-3">
              <button
                type="button"
                onClick={() => submitReview('approve_covered')}
                disabled={submittingReview !== null}
                className="inline-flex items-center gap-2 rounded-xl bg-emerald-600 px-4 py-2.5 text-sm font-semibold text-white shadow-lg shadow-emerald-500/20 transition-all duration-200 hover:bg-emerald-500 hover:scale-[1.02] active:scale-[0.98] disabled:opacity-60 disabled:hover:scale-100"
              >
                {submittingReview === 'approve_covered' ? (
                  <Loader2 className="h-4 w-4 animate-spin" aria-hidden />
                ) : (
                  <CheckCircle2 className="h-4 w-4" aria-hidden />
                )}
                {t('detail.approve')}
              </button>
              <button
                type="button"
                onClick={() => submitReview('reject_not_covered')}
                disabled={submittingReview !== null}
                className="inline-flex items-center gap-2 rounded-xl bg-rose-600 px-4 py-2.5 text-sm font-semibold text-white shadow-lg shadow-rose-500/20 transition-all duration-200 hover:bg-rose-500 hover:scale-[1.02] active:scale-[0.98] disabled:opacity-60 disabled:hover:scale-100"
              >
                {submittingReview === 'reject_not_covered' ? (
                  <Loader2 className="h-4 w-4 animate-spin" aria-hidden />
                ) : (
                  <XCircle className="h-4 w-4" aria-hidden />
                )}
                {t('detail.reject')}
              </button>
              <button
                type="button"
                onClick={() => submitReview('request_info')}
                disabled={submittingReview !== null}
                className="inline-flex items-center gap-2 rounded-xl border border-amber-500/40 bg-amber-500/10 px-4 py-2.5 text-sm font-semibold text-amber-200 transition-all duration-200 hover:bg-amber-500/20 hover:scale-[1.02] active:scale-[0.98] disabled:opacity-60 disabled:hover:scale-100"
              >
                {submittingReview === 'request_info' ? (
                  <Loader2 className="h-4 w-4 animate-spin" aria-hidden />
                ) : (
                  <FileSearch className="h-4 w-4" aria-hidden />
                )}
                {t('detail.requestInfo')}
              </button>
            </div>
          </div>
        </section>
      )}

      {detail.review?.decision && (
        <div className="flex flex-wrap items-center gap-3 rounded-2xl border border-emerald-500/30 bg-emerald-500/10 px-5 py-4 text-sm text-slate-300 backdrop-blur-sm">
          <BadgeCheck className="h-5 w-5 shrink-0 text-emerald-400" />
          <span className="font-medium text-emerald-200">{t('detail.reviewRecorded')}</span>
          <strong className="text-white">
            {labels.reviewAction(detail.review.decision)}
          </strong>
          {detail.review.reviewed_by && (
            <span className="text-slate-400">{t('detail.reviewedBy', { b: detail.review.reviewed_by })}</span>
          )}
          {detail.review.reviewed_at && (
            <span className="text-slate-400">{t('detail.reviewedOn', { d: fmtDateTime(detail.review.reviewed_at) })}</span>
          )}
          {detail.review.comment && (
            <span className="w-full mt-1 text-xs font-medium text-slate-400 italic">« {detail.review.comment} »</span>
          )}
        </div>
      )}

      <Tabs
        items={TAB_ITEMS.map((it) => ({ ...it }))}
        active={tab}
        onChange={(id) => setTab(id as TabId)}
        ariaLabel={t('detail.tabsAria')}
      />

      {tab === 'overview' && (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
          <section className="rounded-2xl border border-slate-800/60 bg-slate-900/50 p-6 shadow-xl shadow-black/20 backdrop-blur-xl">
            <h3 className="mb-4 text-xs font-semibold uppercase tracking-wider text-slate-400">
              {t('detail.ovSinistre')}
            </h3>
            <dl className="space-y-3 text-sm">
              <Row label={t('detail.ovIncidentDate')}>
                {fmtDate(String(detail.form.incident?.date ?? ''))}
              </Row>
              <Row label={t('detail.ovLocation')}>{String(detail.form.incident?.location ?? '—')}</Row>
              <Row label={t('detail.ovDescription')}>
                {String(detail.form.incident?.description ?? '—')}
              </Row>
              <Row label={t('detail.ovAmount')}>
                {fmtEur(Number(detail.form.incident?.estimated_amount_eur) || null)}
              </Row>
              <Row label={t('detail.ovDeclaredAt')}>
                {fmtDateTime(String(detail.form.declared_at ?? ''))}
              </Row>
            </dl>
            <h3 className="mb-4 mt-6 text-xs font-semibold uppercase tracking-wider text-slate-400">
              {t('detail.ovPolicy')}
            </h3>
            <dl className="space-y-3 text-sm">
              <Row label={t('detail.ovPolicyId')}>
                <span className="font-mono text-indigo-300">{String(detail.form.policy?.policy_id ?? '—')}</span>
              </Row>
              <Row label={t('detail.ovCoverage')}>{String(detail.form.policy?.coverage ?? '—')}</Row>
              <Row label={t('detail.ovDeductible')}>
                {fmtEur(Number(detail.form.policy?.deductible_eur) || null)}
              </Row>
            </dl>
          </section>

          <section className="rounded-2xl border border-slate-800/60 bg-slate-900/50 p-6 shadow-xl shadow-black/20 backdrop-blur-xl">
            <h3 className="mb-4 text-xs font-semibold uppercase tracking-wider text-slate-400">
              {t('detail.ovDocs')}
            </h3>
            <ul className="space-y-3">
              {documents.map((d) => (
                <li
                  key={d.doc_id}
                  className="flex items-center gap-4 rounded-xl border border-slate-800/60 bg-slate-950/40 p-3 transition-colors hover:border-slate-700"
                >
                  {isImageDoc(d) ? (
                    <div className="h-12 w-16 shrink-0 overflow-hidden rounded-lg ring-1 ring-slate-800">
                      <DocThumb claimId={claim.claim_id} docId={d.doc_id} alt={`${t('detail.preview')} ${d.filename}`} />
                    </div>
                  ) : (
                    <div className="flex h-12 w-16 shrink-0 items-center justify-center rounded-lg bg-slate-800/60 ring-1 ring-slate-700">
                      <FileText className="h-5 w-5 text-slate-400" />
                    </div>
                  )}
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-sm font-medium text-slate-200">{d.filename}</p>
                    <p className="text-xs text-slate-500">
                      {d.doc_type} · {fmtBytes(d.size_bytes)}
                    </p>
                  </div>
                  <Badge color={docStatusColor(d.status)}>{labels.docStatus(d.status)}</Badge>
                </li>
              ))}
              {documents.length === 0 && (
                <li className="text-sm text-slate-500">{t('detail.noDocsList')}</li>
              )}
            </ul>
          </section>

          <section className="rounded-2xl border border-slate-800/60 bg-slate-900/50 p-6 shadow-xl shadow-black/20 backdrop-blur-xl">
            <h3 className="mb-4 text-xs font-semibold uppercase tracking-wider text-slate-400">
              {t('detail.ovQa')}
            </h3>
            <div className="space-y-5">
              <div>
                <p className="mb-2 flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-slate-400">
                  <Info className="h-4 w-4 text-sky-400" /> {t('detail.ovMissing')}
                </p>
                {decision?.missing_info?.length ? (
                  <ul className="list-inside list-disc space-y-1.5 text-sm font-medium text-amber-200">
                    {decision.missing_info.map((m, i) => (
                      <li key={i}>{m}</li>
                    ))}
                  </ul>
                ) : (
                  <p className="text-sm text-slate-500">{t('detail.ovNoneMissing')}</p>
                )}
              </div>
              <div>
                <p className="mb-2 flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-slate-400">
                  <TriangleAlert className="h-4 w-4 text-rose-400" /> {t('detail.ovAnomalies')}
                </p>
                {decision?.anomalies?.length ? (
                  <ul className="list-inside list-disc space-y-1.5 text-sm font-medium text-rose-200">
                    {decision.anomalies.map((a, i) => (
                      <li key={i}>{a}</li>
                    ))}
                  </ul>
                ) : (
                  <p className="text-sm text-slate-500">{t('detail.ovNoneAnomalies')}</p>
                )}
              </div>
            </div>
          </section>

          <section className="rounded-2xl border border-slate-800/60 bg-slate-900/50 p-6 shadow-xl shadow-black/20 backdrop-blur-xl">
            <h3 className="mb-4 text-xs font-semibold uppercase tracking-wider text-slate-400">
              {t('detail.ovVerified')}
            </h3>
            {contractEvidences.length === 0 ? (
              <p className="text-sm text-slate-500">{t('detail.ovNoContract')}</p>
            ) : (
              <ul className="space-y-3 text-sm">
                {contractEvidences.map((e) => (
                  <li key={e.evidence_id} className="rounded-xl border border-slate-800/60 bg-slate-950/40 p-4 ring-1 ring-inset ring-slate-800/30">
                    <p className="font-mono text-xs font-semibold text-emerald-400">{e.evidence_id}</p>
                    <p className="mt-1.5 text-slate-200">{e.claim}</p>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </div>
      )}

      {tab === 'documents' && (
        <div className="space-y-6">
          {documents.length === 0 && (
            <EmptyState
              icon={FileText}
              title={t('detail.noDocs')}
              description={t('detail.noDocsDesc')}
            />
          )}
          {documents.map((d) => {
            const analysis = d.analysis ?? {};
            const method = analysis['extraction_method'];
            const chars = analysis['chars'];
            const estFields = analysis['estimate_fields'];
            return (
              <section key={d.doc_id} className="rounded-2xl border border-slate-800/60 bg-slate-900/50 p-6 shadow-xl shadow-black/20 backdrop-blur-xl">
                <div className="flex flex-wrap items-center gap-4 border-b border-slate-800/60 pb-4 mb-4">
                  {isImageDoc(d) ? (
                    <ImageIcon className="h-5 w-5 text-sky-400" />
                  ) : (
                    <FileText className="h-5 w-5 text-slate-300" />
                  )}
                  <div className="min-w-0 flex-1">
                    <p className="truncate font-mono text-sm font-semibold text-slate-100">{d.filename}</p>
                    <p className="text-xs text-slate-500">
                      {d.doc_id} · {d.doc_type} · {fmtBytes(d.size_bytes)}
                    </p>
                  </div>
                  <Badge color={docStatusColor(d.status)}>{labels.docStatus(d.status)}</Badge>
                </div>

                <div className="grid grid-cols-1 gap-6 md:grid-cols-3 mb-6">
                  <div>
                    <p className="text-xs font-semibold uppercase tracking-wider text-slate-500 mb-1">{t('detail.docMethod')}</p>
                    <p className="text-sm font-medium text-slate-200">{method ? String(method) : '—'}</p>
                  </div>
                  <div>
                    <p className="text-xs font-semibold uppercase tracking-wider text-slate-500 mb-1">{t('detail.docChars')}</p>
                    <p className="text-sm font-medium tabular-nums text-slate-200">
                      {typeof chars === 'number' ? chars.toLocaleString('fr-FR') : d.ocr_text ? d.ocr_text.length : '—'}
                    </p>
                  </div>
                  <div>
                    <p className="text-xs font-semibold uppercase tracking-wider text-slate-500 mb-1">{t('detail.docOcr')}</p>
                    <p className="text-sm font-medium text-slate-200">
                      {d.ocr_text ? t('detail.docOcrOk') : t('detail.docOcrNone')}
                    </p>
                  </div>
                </div>

                {estFields != null && typeof estFields === 'object' && (
                  <div className="mb-6">
                    <p className="text-xs font-semibold uppercase tracking-wider text-slate-500 mb-2">{t('detail.docEstFields')}</p>
                    <JsonBlock value={estFields} />
                  </div>
                )}

                {isImageDoc(d) && (
                  <div className="mb-6 max-w-md">
                    <p className="text-xs font-semibold uppercase tracking-wider text-slate-500 mb-2">{t('detail.preview')}</p>
                    <DocImage claimId={claim.claim_id} docId={d.doc_id} alt={`${t('detail.preview')} ${d.filename}`} />
                  </div>
                )}

                <div>
                  <p className="text-xs font-semibold uppercase tracking-wider text-slate-500 mb-2">{t('detail.docOcrText')}</p>
                  {d.ocr_text ? (
                    <pre className="max-h-96 overflow-y-auto whitespace-pre-wrap rounded-xl border border-slate-800/60 bg-slate-950/60 p-4 text-xs font-mono leading-relaxed text-slate-300 backdrop-blur-sm">
                      {d.ocr_text}
                    </pre>
                  ) : (
                    <p className="text-sm text-slate-500">{t('detail.docNoOcr')}</p>
                  )}
                </div>
              </section>
            );
          })}
        </div>
      )}

      {tab === 'images' && (
        <div className="space-y-6">
          {imageDocs.length === 0 && (
            <EmptyState
              icon={ImageIcon}
              title={t('detail.imgNone')}
              description={t('detail.imgNoneDesc')}
            />
          )}
          {imageDocs.map((d) => {
            const ia = getImageAnalysis(d);
            return (
              <section key={d.doc_id} className="rounded-2xl border border-slate-800/60 bg-slate-900/50 p-6 shadow-xl shadow-black/20 backdrop-blur-xl">
                <div className="grid grid-cols-1 gap-8 lg:grid-cols-2">
                  <div>
                    <DocImage
                      claimId={claim.claim_id}
                      docId={d.doc_id}
                      bbox={ia?.bbox ?? null}
                      width={ia?.width}
                      height={ia?.height}
                      alt={`${t('detail.tabImages')} ${d.filename}`}
                    />
                    {ia?.bbox && ia?.width && ia?.height && (
                      <p className="mt-3 text-xs font-mono text-slate-500">
                        {t('detail.imgBbox', {
                          b: ia.bbox.map((n) => Math.round(n)).join(', '),
                        })}
                      </p>
                    )}
                  </div>
                  <div className="space-y-5">
                    <div className="flex flex-wrap items-center gap-3">
                      <h3 className="font-mono text-sm font-semibold text-slate-100">{d.filename}</h3>
                      <Badge color={ia?.damage_detected ? 'rose' : 'emerald'} title={t('detail.imgDamageTip')}>
                        {ia?.damage_detected ? t('detail.imgDamage') : t('detail.imgNoDamage')}
                      </Badge>
                      {ia?.analysis_path && (
                        <Badge color="slate" title={t('detail.imgPathTip')}>
                          {labels.path(ia.analysis_path)}
                        </Badge>
                      )}
                    </div>
                    <dl className="grid grid-cols-2 gap-x-6 gap-y-4 text-sm">
                      <Detail
                        label={t('detail.imgZone')}
                        value={ia?.zone_label ?? t('detail.imgNotLocated')}
                      />
                      <Detail
                        label={t('detail.imgSeverity')}
                        value={ia?.severity ? (labels.severity(ia.severity) ?? ia.severity) : '—'}
                      />
                      <Detail
                        label={t('detail.imgType')}
                        value={ia?.damage_type ? labels.damage(ia.damage_type) : '—'}
                      />
                      <Detail
                        label={t('detail.imgConfidence')}
                        value={ia?.confidence != null ? fmtPercent(numOr(ia.confidence, 0)) : '—'}
                      />
                      {ia?.damage_type_confidence != null && (
                        <Detail
                          label={t('detail.imgConfType')}
                          value={fmtPercent(numOr(ia.damage_type_confidence, 0))}
                        />
                      )}
                      {ia?.severity_confidence != null && (
                        <Detail
                          label={t('detail.imgConfSeverity')}
                          value={fmtPercent(numOr(ia.severity_confidence, 0))}
                        />
                      )}
                      {ia?.damage_extent_ratio != null && (
                        <Detail
                          label={t('detail.imgExtent')}
                          value={`${(numOr(ia.damage_extent_ratio, 0) * 100).toFixed(2)} %`}
                        />
                      )}
                      <Detail
                        label={t('detail.imgDims')}
                        value={ia?.width && ia?.height ? `${ia.width} × ${ia.height} px` : '—'}
                      />
                    </dl>
                    {ia?.limitation && (
                      <p className="rounded-xl border border-amber-500/30 bg-amber-500/10 p-3 text-xs font-medium text-amber-200">
                        {ia.limitation}
                      </p>
                    )}
                    {ia?.severity_basis && (
                      <p className="text-xs text-slate-500">
                        {t('detail.imgSeverityBasis', { b: ia.severity_basis })}
                      </p>
                    )}
                  </div>
                </div>
              </section>
            );
          })}
        </div>
      )}

      {tab === 'contract' && (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
          <section className="rounded-2xl border border-slate-800/60 bg-slate-900/50 p-6 shadow-xl shadow-black/20 backdrop-blur-xl">
            <h3 className="mb-4 text-xs font-semibold uppercase tracking-wider text-slate-400">
              {t('detail.ctEvidence')}
            </h3>
            {contractEvidences.length === 0 ? (
              <p className="text-sm text-slate-500">{t('detail.ctNoEvidence')}</p>
            ) : (
              <ul className="space-y-3">
                {contractEvidences.map((e) => {
                  const clauseId = String(e.attributes?.['clause_id'] ?? '');
                  const clause = clauses.find((c) => c.clause_id === clauseId);
                  const clauseIds = Array.isArray(e.attributes?.['clause_ids'])
                    ? (e.attributes['clause_ids'] as string[])
                    : [];
                  return (
                    <li key={e.evidence_id} className="rounded-xl border border-slate-800/60 bg-slate-950/40 p-4 ring-1 ring-inset ring-slate-800/30">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-mono text-xs font-semibold text-emerald-400">{e.evidence_id}</span>
                        {clauseId && <Badge color="violet">{clauseId}</Badge>}
                        {clauseIds.length > 0 && <Badge color="violet">{clauseIds.join(', ')}</Badge>}
                      </div>
                      <p className="mt-3 text-sm text-slate-200">{e.claim}</p>
                      {clause && (
                        <p className="mt-3 border-s-2 border-violet-500/60 ps-3 text-xs italic text-slate-400">
                          « {clause.text} »
                        </p>
                      )}
                      <p className="mt-3 text-xs text-slate-500">
                        {t('common.sourceLabel')}
                        <span className="ml-1 font-mono text-slate-300">{e.source_ref || '—'}</span> ·{' '}
                        {t('detail.ctRelevance', { p: fmtPercent(e.confidence) })}
                      </p>
                    </li>
                  );
                })}
              </ul>
            )}
          </section>

          <section className="rounded-2xl border border-slate-800/60 bg-slate-900/50 p-6 shadow-xl shadow-black/20 backdrop-blur-xl">
            <h3 className="mb-4 text-xs font-semibold uppercase tracking-wider text-slate-400">
              {t('detail.ctClauses', { n: clauses.length })}
            </h3>
            {clauses.length === 0 ? (
              <p className="text-sm text-slate-500">{t('detail.ctClausesFail')}</p>
            ) : (
              <div className="max-h-[500px] overflow-y-auto pe-2">
                <table className="w-full text-sm">
                  <thead className="sticky top-0 bg-slate-900/95 backdrop-blur-sm z-10">
                    <tr className="border-b border-slate-800 text-start text-xs uppercase tracking-wider text-slate-500">
                      <th className="py-3 pe-3 font-semibold">{t('detail.ctThClause')}</th>
                      <th className="py-3 pe-3 font-semibold">{t('detail.ctThTitle')}</th>
                      <th className="py-3 font-semibold">{t('detail.ctThCited')}</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/60">
                    {clauses.map((c) => {
                      const cited = citedClauseIds.has(c.clause_id);
                      return (
                        <tr key={c.clause_id} className={`transition-colors ${cited ? 'bg-violet-500/5' : 'hover:bg-slate-800/30'}`}>
                          <td className="py-3 pe-3 font-mono text-xs font-semibold text-violet-400">{c.clause_id}</td>
                          <td className="py-3 pe-3">
                            <p className="text-sm font-medium text-slate-200">{c.title}</p>
                            <p className="mt-1 line-clamp-2 text-xs text-slate-500">{c.text}</p>
                          </td>
                          <td className="py-3">
                            {cited ? (
                              <Badge color="violet">{t('detail.ctCited')}</Badge>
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

      {tab === 'fraud' && (
        <div className="space-y-6">
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
            <section
              className="rounded-2xl border border-slate-800/60 bg-slate-900/50 p-6 shadow-xl shadow-black/20 backdrop-blur-xl flex flex-col items-center justify-center"
              aria-label={t('detail.fraudScore')}
            >
              <h3 className="mb-4 text-xs font-semibold uppercase tracking-wider text-slate-400">
                {t('detail.fraudScore')}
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
                        background={{ fill: chart.track }}
                        fill={fraudScoreHex(score)}
                      />
                    </RadialBarChart>
                  </ResponsiveContainer>
                </div>
                <div className="pointer-events-none absolute inset-0" aria-hidden>
                  <div
                    className="absolute start-1/2 top-1/2 w-[3px] rounded-full"
                    style={{
                      height: '15%',
                      transform: 'translate(-50%, 0) rotate(168deg)',
                      transformOrigin: 'top center',
                      background: chart.marker,
                      opacity: 0.9,
                    }}
                  />
                </div>
                <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center pt-4">
                  <span className="text-4xl font-bold tabular-nums text-white">
                    {score === null || score === undefined ? '—' : score.toFixed(1)}
                  </span>
                  <span className="text-xs font-medium text-slate-500">/ 100</span>
                </div>
              </div>
              <p className="mt-4 flex items-center gap-2 text-xs font-medium text-slate-400">
                <span className="inline-block h-2 w-3 rounded-sm bg-slate-100" aria-hidden />
                {t('detail.fraudThreshold')}
              </p>
              <div className="mt-3">
                <FraudScoreBadge score={score} />
              </div>
            </section>

            <section className="rounded-2xl border border-slate-800/60 bg-slate-900/50 p-6 shadow-xl shadow-black/20 backdrop-blur-xl">
              <h3 className="mb-4 text-xs font-semibold uppercase tracking-wider text-slate-400">
                {t('detail.fraudSignals')}
              </h3>
              {decision?.fraud_signals?.length ? (
                <ul className="space-y-3">
                  {decision.fraud_signals.map((s, i) => (
                    <li
                      key={i}
                      className="flex items-start gap-3 rounded-xl border border-slate-800/60 bg-slate-950/40 p-3 text-sm font-medium text-slate-200 ring-1 ring-inset ring-slate-800/30"
                    >
                      <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" />
                      {s}
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-sm text-slate-500">{t('detail.fraudNoSignals')}</p>
              )}
            </section>

            <section className="rounded-2xl border border-slate-800/60 bg-slate-900/50 p-6 shadow-xl shadow-black/20 backdrop-blur-xl">
              <h3 className="mb-4 text-xs font-semibold uppercase tracking-wider text-slate-400">
                {t('detail.fraudDecompo')}
              </h3>
              <dl className="space-y-4 text-sm">
                <div className="flex items-center justify-between gap-2 rounded-lg bg-slate-950/40 p-3 ring-1 ring-inset ring-slate-800/30">
                  <dt className="text-slate-400">{t('detail.fraudGlobal')}</dt>
                  <dd className="font-bold tabular-nums text-white">
                    {score != null ? score.toFixed(1) : '—'}
                  </dd>
                </div>
                {fraudEvidences.slice(0, 4).map((e) => {
                  const ruleScore = Number(e.attributes?.['rule_score']);
                  return Number.isFinite(ruleScore) ? (
                    <div key={e.evidence_id} className="flex items-center justify-between gap-2">
                      <dt className="text-slate-400">{t('detail.fraudRuleScore')}</dt>
                      <dd className="font-semibold tabular-nums text-slate-200">
                        {(ruleScore * 100).toFixed(1)}
                      </dd>
                    </div>
                  ) : null;
                })}
                <div className="flex items-center justify-between gap-2">
                  <dt className="text-slate-400">{t('detail.fraudEvidenceCount')}</dt>
                  <dd className="font-semibold tabular-nums text-slate-200">{fraudEvidences.length}</dd>
                </div>
              </dl>
              <p className="mt-4 text-xs text-slate-500">{t('detail.fraudFusionNote')}</p>
            </section>
          </div>

          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <section className="rounded-2xl border border-slate-800/60 bg-slate-900/50 p-6 shadow-xl shadow-black/20 backdrop-blur-xl">
              <h3 className="mb-4 text-xs font-semibold uppercase tracking-wider text-slate-400">
                {t('detail.fraudMlFactors')}
              </h3>
              <FraudFactors factors={decision?.fraud_factors ?? []} />
            </section>

            <div className="space-y-6">
              {fraudEvidences.length > 0 && (
                <section className="rounded-2xl border border-slate-800/60 bg-slate-900/50 p-6 shadow-xl shadow-black/20 backdrop-blur-xl">
                  <h3 className="mb-4 text-xs font-semibold uppercase tracking-wider text-slate-400">
                    {t('detail.fraudEvidenceTitle')}
                  </h3>
                  <ul className="space-y-3">
                    {fraudEvidences.map((e) => {
                      const severity = String(e.attributes?.['severity'] ?? '');
                      const code = String(e.attributes?.['code'] ?? '');
                      return (
                        <li
                          key={e.evidence_id}
                          className="rounded-xl border border-slate-800/60 bg-slate-950/40 p-4 text-sm ring-1 ring-inset ring-slate-800/30"
                        >
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="font-mono text-xs font-semibold text-rose-400">{e.evidence_id}</span>
                            {code && <Badge color="rose">{code}</Badge>}
                            {severity && (
                              <Badge
                                color={
                                  severity === 'high' ? 'rose' : severity === 'medium' ? 'amber' : 'slate'
                                }
                              >
                                {severity === 'high'
                                  ? t('detail.fraudSevHigh')
                                  : severity === 'medium'
                                    ? t('detail.fraudSevMedium')
                                    : t('detail.fraudSevLow')}
                              </Badge>
                            )}
                          </div>
                          <p className="mt-3 text-slate-200">{e.claim}</p>
                        </li>
                      );
                    })}
                  </ul>
                </section>
              )}

              <section
                className="rounded-2xl border border-indigo-500/30 bg-indigo-500/10 p-5 backdrop-blur-sm"
                aria-label={t('dash.reminderLabel')}
              >
                <div className="flex items-start gap-3">
                  <Bot className="mt-0.5 h-5 w-5 shrink-0 text-indigo-400" />
                  <p className="text-sm font-medium leading-relaxed text-indigo-200">
                    {t('detail.fraudEncart')}
                  </p>
                </div>
              </section>
            </div>
          </div>
        </div>
      )}

      {tab === 'decision' && (
        <div className="space-y-6">
          {!decision ? (
            <EmptyState
              icon={Gavel}
              title={t('detail.decNone')}
              description={claim.status === 'failed' ? t('detail.decFailed') : t('detail.decPending')}
              action={
                <button
                  type="button"
                  className="inline-flex items-center gap-2 rounded-xl bg-indigo-600 px-4 py-2.5 text-sm font-semibold text-white shadow-lg shadow-indigo-500/20 transition-all duration-200 hover:bg-indigo-500 hover:scale-[1.02] active:scale-[0.98]"
                  onClick={reprocess}
                  disabled={processing}
                >
                  {t('detail.decReprocess')}
                </button>
              }
            />
          ) : (
            <>
              <section className="rounded-2xl border border-slate-800/60 bg-slate-900/50 p-6 shadow-xl shadow-black/20 backdrop-blur-xl">
                <div className="flex flex-col sm:flex-row flex-wrap items-start gap-6">
                  <span
                    className={`rounded-xl px-6 py-3 text-xl font-bold tracking-tight shadow-lg ${
                      decision.decision === 'COVERED'
                        ? 'bg-emerald-500/15 text-emerald-300 ring-1 ring-inset ring-emerald-500/30'
                        : decision.decision === 'NOT_COVERED'
                          ? 'bg-rose-500/15 text-rose-300 ring-1 ring-inset ring-rose-500/30'
                          : 'bg-amber-500/15 text-amber-300 ring-1 ring-inset ring-amber-500/30'
                    }`}
                  >
                    {labels.decision(decision.decision)}
                  </span>
                  <div className="space-y-2 text-sm flex-1">
                    <p className="text-slate-400">
                      {t('detail.decRoute')}{' '}
                      <span className="font-semibold text-slate-100">{labels.route(decision.route ?? '')}</span>
                    </p>
                    <p className="text-slate-400">
                      {t('detail.engine')}{' '}
                      <span className="font-semibold text-slate-100">
                        {decision.engine === 'human' ? t('detail.engineHuman') : t('detail.engineArbiterFull')}
                      </span>
                    </p>
                    <p className="text-slate-400">
                      {t('detail.decAmount')}{' '}
                      <span className="font-bold text-white">{fmtEur(amount)}</span>
                    </p>
                    <p className="text-slate-400">
                      {t('detail.confidence')}{' '}
                      <span className="font-semibold text-slate-100">
                        {decision.confidence != null ? fmtPercent(decision.confidence) : '—'}
                      </span>
                    </p>
                  </div>
                  <div className="sm:ms-auto">
                    <Badge color={decision.engine === 'human' ? 'amber' : 'indigo'}>
                      {decision.engine === 'human' ? (
                        <>
                          <BadgeCheck className="h-3.5 w-3.5" /> human
                        </>
                      ) : (
                        <>
                          <Bot className="h-3.5 w-3.5" /> arbiter
                        </>
                      )}
                    </Badge>
                  </div>
                </div>
                {claim.error_state && (
                  <p className="mt-5 rounded-xl border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm font-medium text-rose-300">
                    <strong>{t('detail.errorStateLabel')}</strong>{' '}
                    {labels.errState(claim.error_state)} ({claim.error_state})
                  </p>
                )}
              </section>

              <section className="rounded-2xl border border-slate-800/60 bg-slate-900/50 p-6 shadow-xl shadow-black/20 backdrop-blur-xl">
                <h3 className="mb-4 flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-slate-400">
                  <Quote className="h-4 w-4 text-indigo-400" />
                  {t('detail.decCitations', { n: decision.citations.length })}
                </h3>
                {decision.citations.length === 0 ? (
                  <p className="text-sm text-slate-500">{t('detail.decNoCitations')}</p>
                ) : (
                  <CitationChips citations={decision.citations} evidences={evidences} clauses={clauses} />
                )}
              </section>

              <section className="rounded-2xl border border-slate-800/60 bg-slate-900/50 p-6 shadow-xl shadow-black/20 backdrop-blur-xl">
                <h3 className="mb-4 text-xs font-semibold uppercase tracking-wider text-slate-400">
                  {t('detail.decJustification')}
                </h3>
                <p className="whitespace-pre-wrap text-sm leading-relaxed text-slate-200">
                  {decision.justification || '—'}
                </p>
              </section>

              <section className="rounded-2xl border border-slate-800/60 bg-slate-900/50 p-6 shadow-xl shadow-black/20 backdrop-blur-xl">
                <h3 className="mb-4 flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-slate-400">
                  <ScrollText className="h-4 w-4 text-indigo-400" />
                  {t('detail.decLetter')}
                </h3>
                {decision.letter ? (
                  <pre className="max-h-96 overflow-y-auto whitespace-pre-wrap rounded-xl border border-indigo-500/30 bg-slate-950/60 p-5 text-sm leading-relaxed text-slate-200 backdrop-blur-sm">
                    {decision.letter}
                  </pre>
                ) : (
                  <p className="text-sm text-slate-500">{t('detail.decNoLetter')}</p>
                )}
                <p className="mt-3 text-xs text-slate-500">
                  {t('detail.decLetterGen', { d: fmtDateTime(decision.created_at) })}
                </p>
              </section>
            </>
          )}
        </div>
      )}

      {tab === 'evidence' && (
        <section className="rounded-2xl border border-slate-800/60 bg-slate-900/50 shadow-xl shadow-black/20 backdrop-blur-xl overflow-hidden">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800/60 bg-slate-950/30 px-6 py-4">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
              {t('detail.evStore', { n: evidences.length })}
            </h3>
            <p className="text-xs font-medium text-slate-500">{t('detail.evTrace')}</p>
          </div>
          {evidences.length === 0 ? (
            <div className="p-8">
              <EmptyState
                icon={ListChecks}
                title={t('detail.evNone')}
                description={t('detail.evNoneDesc')}
              />
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[820px] text-sm">
                <thead>
                  <tr className="border-b border-slate-800/60 text-start text-xs uppercase tracking-wider text-slate-500">
                    <th className="px-6 py-4 font-semibold">{t('detail.evThId')}</th>
                    <th className="px-6 py-4 font-semibold">{t('detail.evThType')}</th>
                    <th className="px-6 py-4 font-semibold">{t('detail.evThClaim')}</th>
                    <th className="px-6 py-4 font-semibold">{t('detail.evThConf')}</th>
                    <th className="px-6 py-4 font-semibold">{t('detail.evThRef')}</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/60">
                  {evidences.map((e) => (
                    <tr key={e.evidence_id} className="group align-top transition-colors duration-200 hover:bg-indigo-500/5">
                      <td className="px-6 py-4 font-mono text-xs font-semibold text-indigo-400">{e.evidence_id}</td>
                      <td className="px-6 py-4">
                        <Badge color={SOURCE_TYPE_COLORS[e.source_type] ?? 'slate'}>
                          {labels.source(e.source_type)}
                        </Badge>
                      </td>
                      <td className="max-w-md px-6 py-4 text-slate-200">{e.claim}</td>
                      <td className="px-6 py-4">
                        <div className="flex items-center gap-3">
                          <div className="h-2 w-24 overflow-hidden rounded-full bg-slate-800">
                            <div
                              className={`h-full rounded-full transition-all duration-500 ${
                                e.confidence >= 0.8
                                  ? 'bg-emerald-500'
                                  : e.confidence >= 0.6
                                    ? 'bg-amber-500'
                                    : 'bg-rose-500'
                              }`}
                              style={{ width: `${Math.round(e.confidence * 100)}%` }}
                            />
                          </div>
                          <span className="text-xs font-semibold tabular-nums text-slate-300">
                            {(e.confidence * 100).toFixed(0)} %
                          </span>
                        </div>
                      </td>
                      <td className="px-6 py-4 font-mono text-xs text-slate-500">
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

      {tab === 'audit' && (
        <section className="rounded-2xl border border-slate-800/60 bg-slate-900/50 p-6 shadow-xl shadow-black/20 backdrop-blur-xl">
          <h3 className="mb-6 text-xs font-semibold uppercase tracking-wider text-slate-400">
            {t('detail.auditTitle', { n: detail.audit.length })}
          </h3>
          <AuditTimeline events={detail.audit} />
        </section>
      )}
    </div>
  );
}

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex flex-wrap items-baseline justify-between gap-3 border-b border-slate-800/60 pb-3 last:border-0 last:pb-0">
      <dt className="text-xs font-semibold uppercase tracking-wider text-slate-500">{label}</dt>
      <dd className="text-end text-sm font-medium text-slate-200">{children}</dd>
    </div>
  );
}

function Detail({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <dt className="text-xs font-semibold uppercase tracking-wider text-slate-500">{label}</dt>
      <dd className="mt-1 text-sm font-medium text-slate-200">{value}</dd>
    </div>
  );
}