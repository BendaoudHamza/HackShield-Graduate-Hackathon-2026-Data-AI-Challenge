import type { LucideIcon } from 'lucide-react';
import type { ReactNode } from 'react';

export function EmptyState({
  icon: Icon,
  title,
  description,
  action,
}: {
  icon: LucideIcon;
  title: string;
  description?: string;
  action?: ReactNode;
}) {
  return (
    <div className="flex flex-col items-center justify-center gap-4 rounded-2xl border border-dashed border-slate-700/60 bg-slate-900/30 px-8 py-16 text-center backdrop-blur-sm">
      <div className="flex h-14 w-14 items-center justify-center rounded-2xl bg-gradient-to-br from-slate-800 to-slate-900 ring-1 ring-inset ring-slate-700/50 shadow-lg shadow-black/20">
        <Icon className="h-6 w-6 text-slate-400" />
      </div>
      <div className="space-y-1.5">
        <p className="text-base font-semibold text-slate-200">{title}</p>
        {description && <p className="mx-auto max-w-md text-sm font-medium text-slate-500">{description}</p>}
      </div>
      {action && <div className="mt-2">{action}</div>}
    </div>
  );
}