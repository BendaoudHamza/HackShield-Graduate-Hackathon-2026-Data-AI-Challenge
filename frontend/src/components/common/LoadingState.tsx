import { Loader2 } from "lucide-react";

export function LoadingState({ label = "Loading data..." }: { label?: string }) {
  return (
    <div
      role="status"
      aria-live="polite"
      className="vc-surface flex items-center justify-center gap-2.5 px-6 py-10 text-sm text-[#64748B]"
    >
      <Loader2 className="h-4 w-4 animate-spin text-[#1D4ED8]" aria-hidden="true" />
      <span>{label}</span>
    </div>
  );
}
