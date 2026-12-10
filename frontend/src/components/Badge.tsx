export type BadgeColor =
  | 'slate'
  | 'indigo'
  | 'emerald'
  | 'rose'
  | 'amber'
  | 'violet'
  | 'sky';

const COLOR_CLASSES: Record<BadgeColor, string> = {
  slate: 'bg-slate-800/60 text-slate-300 ring-1 ring-inset ring-slate-700/60',
  indigo: 'bg-indigo-500/10 text-indigo-300 ring-1 ring-inset ring-indigo-500/30',
  emerald: 'bg-emerald-500/10 text-emerald-300 ring-1 ring-inset ring-emerald-500/30',
  rose: 'bg-rose-500/10 text-rose-300 ring-1 ring-inset ring-rose-500/30',
  amber: 'bg-amber-500/10 text-amber-300 ring-1 ring-inset ring-amber-500/30',
  violet: 'bg-violet-500/10 text-violet-300 ring-1 ring-inset ring-violet-500/30',
  sky: 'bg-sky-500/10 text-sky-300 ring-1 ring-inset ring-sky-500/30',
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
      className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-2.5 py-1 text-xs font-medium backdrop-blur-sm transition-colors duration-200 ${COLOR_CLASSES[color]} ${className}`}
    >
      {children}
    </span>
  );
}