import type { LucideIcon } from 'lucide-react';

export interface TabItem {
  id: string;
  label: string;
  icon?: LucideIcon;
  count?: number;
}

export function Tabs({
  items,
  active,
  onChange,
  ariaLabel = 'Onglets',
}: {
  items: TabItem[];
  active: string;
  onChange: (id: string) => void;
  ariaLabel?: string;
}) {
  return (
    <div
      role="tablist"
      aria-label={ariaLabel}
      className="flex gap-1.5 overflow-x-auto rounded-2xl border border-slate-800/60 bg-slate-900/50 p-1.5 shadow-xl shadow-black/20 backdrop-blur-xl"
    >
      {items.map((item) => {
        const Icon = item.icon;
        const isActive = item.id === active;
        return (
          <button
            key={item.id}
            type="button"
            role="tab"
            aria-selected={isActive}
            onClick={() => onChange(item.id)}
            className={`group relative flex shrink-0 items-center gap-2 rounded-xl px-4 py-2.5 text-sm font-semibold transition-all duration-200 ${
              isActive
                ? 'bg-indigo-500/10 text-indigo-300 ring-1 ring-inset ring-indigo-500/30 shadow-sm'
                : 'text-slate-400 hover:bg-slate-800/50 hover:text-slate-200'
            }`}
          >
            {Icon && (
              <Icon
                className={`h-4 w-4 transition-colors ${
                  isActive ? 'text-indigo-400' : 'text-slate-500 group-hover:text-slate-300'
                }`}
              />
            )}
            <span>{item.label}</span>
            {typeof item.count === 'number' && (
              <span
                className={`rounded-full px-2 py-0.5 text-[10px] font-bold tabular-nums ring-1 ring-inset ${
                  isActive
                    ? 'bg-indigo-500/20 text-indigo-200 ring-indigo-500/30'
                    : 'bg-slate-800/80 text-slate-400 ring-slate-700/50'
                }`}
              >
                {item.count}
              </span>
            )}
          </button>
        );
      })}
    </div>
  );
}