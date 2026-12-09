/** Carte d'indicateur (KPI) du tableau de bord. */
import type { LucideIcon } from 'lucide-react';

const ACCENTS = {
  indigo: 'text-indigo-400 bg-indigo-500/10 border-indigo-500/30',
  emerald: 'text-emerald-400 bg-emerald-500/10 border-emerald-500/30',
  rose: 'text-rose-400 bg-rose-500/10 border-rose-500/30',
  amber: 'text-amber-400 bg-amber-500/10 border-amber-500/30',
  sky: 'text-sky-400 bg-sky-500/10 border-sky-500/30',
  violet: 'text-violet-400 bg-violet-500/10 border-violet-500/30',
  slate: 'text-slate-300 bg-slate-500/10 border-slate-500/30',
} as const;

export type StatAccent = keyof typeof ACCENTS;

export function StatCard({
  title,
  value,
  icon: Icon,
  accent = 'indigo',
  sub,
}: {
  title: string;
  value: string;
  icon?: LucideIcon;
  accent?: StatAccent;
  sub?: string;
}) {
  return (
    <div className="card-plain flex items-center gap-4 p-4">
      {Icon && (
        <div className={`flex h-11 w-11 shrink-0 items-center justify-center rounded-xl border ${ACCENTS[accent]}`}>
          <Icon className="h-5 w-5" />
        </div>
      )}
      <div className="min-w-0">
        <p className="text-[11px] font-semibold uppercase leading-tight tracking-wide text-slate-400">{title}</p>
        <p className="mt-1 truncate text-xl font-semibold tabular-nums text-slate-100">{value}</p>
        {sub && <p className="mt-0.5 text-xs leading-snug text-slate-500">{sub}</p>}
      </div>
    </div>
  );
}
