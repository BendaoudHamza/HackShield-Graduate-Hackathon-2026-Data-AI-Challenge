/**
 * Toasts maison (aucune lib externe) : provider léger + hook useToast.
 */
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

const KIND_STYLES: Record<ToastKind, { border: string; icon: ReactNode }> = {
  success: { border: 'border-emerald-500/60', icon: <CheckCircle2 className="h-5 w-5 text-emerald-400" /> },
  error: { border: 'border-rose-500/60', icon: <XCircle className="h-5 w-5 text-rose-400" /> },
  warning: { border: 'border-amber-500/60', icon: <AlertTriangle className="h-5 w-5 text-amber-400" /> },
  info: { border: 'border-indigo-500/60', icon: <Info className="h-5 w-5 text-indigo-400" /> },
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
        className="pointer-events-none fixed bottom-4 end-4 z-[100] flex w-[calc(100%-2rem)] max-w-sm flex-col gap-2"
      >
        {toasts.map((t) => (
          <div
            key={t.id}
            role="status"
            className={`pointer-events-auto flex items-start gap-3 rounded-xl border ${
              KIND_STYLES[t.kind].border
            } bg-slate-900 px-4 py-3 shadow-lg shadow-slate-900/15 dark:shadow-black/40`}
          >
            {KIND_STYLES[t.kind].icon}
            <p className="flex-1 text-sm text-slate-100">{t.message}</p>
            <button
              type="button"
              onClick={() => remove(t.id)}
              aria-label="Fermer la notification"
              className="rounded p-0.5 text-slate-400 transition hover:text-slate-200"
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
    // Utilisable hors provider (fallback silencieux)
    return { push: () => undefined };
  }
  return ctx;
}
