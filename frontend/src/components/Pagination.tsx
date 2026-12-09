/** Pagination simple (précédent / suivant / numéro de page) — i18n. */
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
      className="flex flex-wrap items-center justify-between gap-3 px-1 py-3"
    >
      <p className="text-sm text-slate-400" aria-live="polite">
        {t('common.results', {
          from,
          to,
          total: total.toLocaleString('fr-FR'),
          s: total > 1 ? 's' : '',
        })}
      </p>
      <div className="flex items-center gap-2">
        <button
          type="button"
          className="btn-secondary px-3 py-1.5"
          disabled={page <= 1}
          onClick={() => onPageChange(page - 1)}
          aria-label={t('common.prevPage')}
        >
          {t('common.prev')}
        </button>
        <span className="text-sm tabular-nums text-slate-400">
          {t('common.page')} {page} / {totalPages}
        </span>
        <button
          type="button"
          className="btn-secondary px-3 py-1.5"
          disabled={page >= totalPages}
          onClick={() => onPageChange(page + 1)}
          aria-label={t('common.nextPage')}
        >
          {t('common.next')}
        </button>
      </div>
    </nav>
  );
}
