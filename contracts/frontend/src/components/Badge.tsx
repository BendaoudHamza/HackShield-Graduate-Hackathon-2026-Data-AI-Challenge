/** Badge générique coloré. */
export type BadgeColor =
  | 'slate'
  | 'indigo'
  | 'emerald'
  | 'rose'
  | 'amber'
  | 'violet'
  | 'sky';

const COLOR_CLASSES: Record<BadgeColor, string> = {
  slate: 'bg-slate-800/80 text-slate-300 border-slate-700',
  indigo: 'bg-indigo-500/15 text-indigo-300 border-indigo-500/40',
  emerald: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/40',
  rose: 'bg-rose-500/15 text-rose-300 border-rose-500/40',
  amber: 'bg-amber-500/15 text-amber-300 border-amber-500/40',
  violet: 'bg-violet-500/15 text-violet-300 border-violet-500/40',
  sky: 'bg-sky-500/15 text-sky-300 border-sky-500/40',
};

export function Badge({
  color = 'slate',
  children,
  className = '',
  title,
}: {
  color?: BadgeColor;
  children: React.ReactNode;
  className?: string;
  title?: string;
}) {
  return (
    <span
      title={title}
      className={`inline-flex items-center gap-1 whitespace-nowrap rounded-full border px-2.5 py-0.5 text-xs font-medium ${COLOR_CLASSES[color]} ${className}`}
    >
      {children}
    </span>
  );
}
