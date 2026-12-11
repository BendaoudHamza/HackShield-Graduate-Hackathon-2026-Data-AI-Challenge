import { Menu, Wifi, WifiOff } from "lucide-react";

import { useSystemStatus } from "../../api/hooks";
import { ExecutionModeBadge } from "../common/StatusBadge";

interface TopBarProps {
  onOpenMobileMenu: () => void;
}

export function TopBar({ onOpenMobileMenu }: TopBarProps) {
  const { data: status, isLoading, isError } = useSystemStatus();

  return (
    <header className="sticky top-0 z-30 flex h-16 items-center justify-between gap-4 border-b border-[#E2E8F0] bg-white px-4 sm:px-6">
      <div className="flex items-center gap-3">
        <button
          type="button"
          onClick={onOpenMobileMenu}
          aria-label="Open navigation menu"
          className="rounded-md border border-[#E2E8F0] p-2 text-[#0F2942] hover:bg-slate-50 lg:hidden"
        >
          <Menu className="h-4 w-4" aria-hidden="true" />
        </button>
        <div className="flex items-center gap-2.5">
          <span className="text-sm font-semibold text-[#0F2942]">
            VeriClaim Claims Engine
          </span>
          <span className="hidden text-xs text-[#64748B] sm:inline">
            · Automobile Insurance Verification
          </span>
        </div>
      </div>

      <div className="flex items-center gap-2.5 sm:gap-3">
        {status ? (
          <div className="hidden items-center gap-2 md:flex">
            <ExecutionModeBadge mode={status.default_llm_mode} />
            {status.live_llm_available && status.configured_model ? (
              <span
                className="font-mono-code rounded-md border border-indigo-200 bg-indigo-50 px-2 py-0.5 text-xs text-indigo-800"
                title="Live LLM mode is available as explicit opt-in via server configuration."
              >
                Live ready: {status.configured_model}
              </span>
            ) : null}
          </div>
        ) : null}

        <div
          role="status"
          aria-live="polite"
          className={`inline-flex items-center gap-1.5 rounded-md border px-2.5 py-1 text-xs font-medium ${
            isError
              ? "border-rose-200 bg-rose-50 text-rose-800"
              : isLoading
                ? "border-slate-200 bg-slate-50 text-slate-600"
                : "border-emerald-200 bg-emerald-50 text-emerald-800"
          }`}
        >
          {isError ? (
            <>
              <WifiOff className="h-3.5 w-3.5" aria-hidden="true" />
              <span>API Offline</span>
            </>
          ) : isLoading ? (
            <>
              <span className="h-2 w-2 rounded-full bg-slate-400" aria-hidden="true" />
              <span>Connecting…</span>
            </>
          ) : (
            <>
              <Wifi className="h-3.5 w-3.5" aria-hidden="true" />
              <span>API Connected</span>
            </>
          )}
        </div>
      </div>
    </header>
  );
}
