import {
  createContext,
  useCallback,
  useContext,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from 'react';
import { CheckCircle2, Info, X, AlertTriangle, XCircle } from 'lucide-react';

export type ToastKind = 'success' | 'error' | 'warning' | 'info';

interface ToastItem {
  id: number;
  kind: ToastKind;
  message: string;
}

interface ToastContextValue {
  push: (message: string, kind?: ToastKind) => void;
}

const ToastContext = createContext<ToastContextValue | null>(null);

const KIND_STYLES: Record<ToastKind, { bg: string; border: string; icon: ReactNode }> = {
  success: { bg: 'bg-emerald-500/10', border: 'border-emerald-500/30', icon: <CheckCircle2 className="h-5 w-5 text-emerald-400" /> },
  error: { bg: 'bg-rose-500/10', border: 'border-rose-500/30', icon: <XCircle className="h-5 w-5 text-rose-400" /> },
  warning: { bg: 'bg-amber-500/10', border: 'border-amber-500/30', icon: <AlertTriangle className="h-5 w-5 text-amber-400" /> },
  info: { bg: 'bg-indigo-500/10', border: 'border-indigo-500/30', icon: <Info className="h-5 w-5 text-indigo-400" /> },
};

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<ToastItem[]>([]);
  const counter = useRef(0);

  const remove = useCallback((id: number) => {
    setToasts((prev) => prev.filter((t) => t.id !== id));
  }, []);

  const push = useCallback(
    (message: string, kind: ToastKind = 'info') => {
      const id = ++counter.current;
      setToasts((prev) => [...prev.slice(-4), { id, kind, message }]);
      window.setTimeout(() => remove(id), 4500);
    },
    [remove],
  );

  const value = useMemo(() => ({ push }), [push]);

  return (
    <ToastContext.Provider value={value}>
      {children}
      <div
        aria-live="polite"
        className="pointer-events-none fixed bottom-4 end-4 z-[100] flex w-[calc(100%-2rem)] max-w-sm flex-col gap-3"
      >
        {toasts.map((t) => (
          <div
            key={t.id}
            role="status"
            className={`pointer-events-auto flex items-start gap-3 rounded-xl border ${KIND_STYLES[t.kind].border} ${KIND_STYLES[t.kind].bg} px-4 py-3.5 shadow-2xl shadow-black/30 backdrop-blur-xl ring-1 ring-white/5 transition-all duration-300 hover:scale-[1.01]`}
          >
            <div className="shrink-0 pt-0.5">
              {KIND_STYLES[t.kind].icon}
            </div>
            <p className="flex-1 text-sm font-medium text-slate-100">{t.message}</p>
            <button
              type="button"
              onClick={() => remove(t.id)}
              aria-label="Fermer la notification"
              className="shrink-0 rounded-lg p-1 text-slate-400 transition-colors hover:bg-slate-800/50 hover:text-slate-200"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}

export function useToast(): ToastContextValue {
  const ctx = useContext(ToastContext);
  if (!ctx) {
    return { push: () => undefined };
  }
  return ctx;
}