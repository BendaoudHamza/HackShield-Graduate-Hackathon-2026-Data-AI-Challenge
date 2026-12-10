export function Spinner({ className = 'h-5 w-5', ariaLabel = 'Chargement' }: {
  className?: string;
  ariaLabel?: string;
}) {
  return (
    <svg
      className={`animate-spin text-indigo-400 drop-shadow-[0_0_8px_rgba(99,102,241,0.5)] ${className}`}
      viewBox="0 0 24 24"
      fill="none"
      role="img"
      aria-label={ariaLabel}
    >
      <circle className="opacity-20" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" />
      <path
        className="opacity-90"
        fill="currentColor"
        d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z"
      />
    </svg>
  );
}

export function PageLoader({ label = 'Chargement en cours…' }: { label?: string }) {
  return (
    <div className="flex min-h-[50vh] flex-col items-center justify-center gap-4">
      <div className="relative flex items-center justify-center">
        <div className="absolute inset-0 animate-pulse rounded-full bg-indigo-500/20 blur-xl" />
        <Spinner className="relative h-10 w-10" />
      </div>
      <p className="text-sm font-medium text-slate-400 animate-pulse">{label}</p>
    </div>
  );
}