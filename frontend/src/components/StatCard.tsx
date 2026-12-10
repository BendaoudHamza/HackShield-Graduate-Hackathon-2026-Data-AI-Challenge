import type { LucideIcon } from 'lucide-react';

const ACCENTS = {
  indigo: 'text-indigo-400 bg-indigo-500/10 border-indigo-500/30 group-hover:bg-indigo-500/15 group-hover:border-indigo-500/50 group-hover:shadow-indigo-500/20',
  emerald: 'text-emerald-400 bg-emerald-500/10 border-emerald-500/30 group-hover:bg-emerald-500/15 group-hover:border-emerald-500/50 group-hover:shadow-emerald-500/20',
  rose: 'text-rose-400 bg-rose-500/10 border-rose-500/30 group-hover:bg-rose-500/15 group-hover:border-rose-500/50 group-hover:shadow-rose-500/20',
  amber: 'text-amber-400 bg-amber-500/10 border-amber-500/30 group-hover:bg-amber-500/15 group-hover:border-amber-500/50 group-hover:shadow-amber-500/20',
  sky: 'text-sky-400 bg-sky-500/10 border-sky-500/30 group-hover:bg-sky-500/15 group-hover:border-sky-500/50 group-hover:shadow-sky-500/20',
  violet: 'text-violet-400 bg-violet-500/10 border-violet-500/30 group-hover:bg-violet-500/15 group-hover:border-violet-500/50 group-hover:shadow-violet-500/20',
  slate: 'text-slate-300 bg-slate-500/10 border-slate-500/30 group-hover:bg-slate-500/15 group-hover:border-slate-500/50 group-hover:shadow-slate-500/20',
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
    <div className="group relative overflow-hidden rounded-2xl border border-slate-800/60 bg-slate-900/50 p-5 shadow-xl shadow-black/20 backdrop-blur-xl transition-all duration-300 hover:border-slate-700/60 hover:bg-slate-900/70 hover:-translate-y-0.5">
      <div className="absolute inset-0 bg-gradient-to-br from-white/[0.02] to-transparent opacity-0 transition-opacity duration-300 group-hover:opacity-100" />
      <div className="relative flex items-center gap-4">
        {Icon && (
          <div className={`flex h-12 w-12 shrink-0 items-center justify-center rounded-xl border shadow-lg transition-all duration-300 ${ACCENTS[accent]}`}>
            <Icon className="h-5 w-5" />
          </div>
        )}
        <div className="min-w-0 flex-1">
          <p className="text-[10px] font-semibold uppercase leading-tight tracking-wider text-slate-500">{title}</p>
          <p className="mt-1 truncate text-2xl font-bold tabular-nums tracking-tight text-white">{value}</p>
          {sub && <p className="mt-1 text-xs font-medium leading-snug text-slate-500">{sub}</p>}
        </div>
      </div>
    </div>
  );
}