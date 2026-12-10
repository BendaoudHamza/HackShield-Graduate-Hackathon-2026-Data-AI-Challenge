import { useI18n } from '../i18n';

export function Pagination({
  page,
  pageSize,
  total,
  onPageChange,
}: {
  page: number;
  pageSize: number;
  total: number;
  onPageChange: (page: number) => void;
}) {
  const { t } = useI18n();
  const totalPages = Math.max(1, Math.ceil(total / pageSize));
  if (total === 0) return null;
  const from = (page - 1) * pageSize + 1;
  const to = Math.min(total, page * pageSize);

  return (
    <nav
      aria-label="Pagination"
      className="flex flex-wrap items-center justify-between gap-4 px-1 py-3"
    >
      <p className="text-sm font-medium text-slate-400" aria-live="polite">
        <span className="text-slate-500">{t('common.results', {
          from,
          to,
          total: total.toLocaleString('fr-FR'),
          s: total > 1 ? 's' : '',
        })}</span>
      </p>
      <div className="flex items-center gap-3">
        <button
          type="button"
          className="inline-flex items-center gap-2 rounded-xl border border-slate-700/50 bg-slate-800/50 px-3.5 py-2 text-xs font-semibold text-slate-300 shadow-sm transition-all duration-200 hover:bg-slate-700/50 hover:scale-[1.02] active:scale-[0.98] disabled:cursor-not-allowed disabled:opacity-40 disabled:hover:scale-100"
          disabled={page <= 1}
          onClick={() => onPageChange(page - 1)}
          aria-label={t('common.prevPage')}
        >
          <svg className="h-3.5 w-3.5 rtl:rotate-180" fill="none" viewBox="0 0 24 24" stroke="currentColor">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M15 19l-7-7 7-7" />
          </svg>
          {t('common.prev')}
        </button>
        <div className="flex items-center gap-2 rounded-xl border border-slate-800/60 bg-slate-950/40 px-4 py-2 ring-1 ring-inset ring-slate-800/30">
          <span className="text-xs font-medium text-slate-500">{t('common.page')}</span>
          <span className="text-sm font-bold tabular-nums text-slate-200">{page}</span>
          <span className="text-slate-600">/</span>
          <span className="text-sm font-bold tabular-nums text-slate-400">{totalPages}</span>
        </div>
        <button
          type="button"
          className="inline-flex items-center gap-2 rounded-xl border border-slate-700/50 bg-slate-800/50 px-3.5 py-2 text-xs font-semibold text-slate-300 shadow-sm transition-all duration-200 hover:bg-slate-700/50 hover:scale-[1.02] active:scale-[0.98] disabled:cursor-not-allowed disabled:opacity-40 disabled:hover:scale-100"
          disabled={page >= totalPages}
          onClick={() => onPageChange(page + 1)}
          aria-label={t('common.nextPage')}
        >
          {t('common.next')}
          <svg className="h-3.5 w-3.5 rtl:rotate-180" fill="none" viewBox="0 0 24 24" stroke="currentColor">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 5l7 7-7 7" />
          </svg>
        </button>
      </div>
    </nav>
  );
}