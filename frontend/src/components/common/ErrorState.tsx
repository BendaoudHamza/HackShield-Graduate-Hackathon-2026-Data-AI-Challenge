import { AlertCircle, RefreshCw } from "lucide-react";

import { ApiClientError } from "../../api/client";

interface ErrorStateProps {
  title?: string;
  error: unknown;
  onRetry?: () => void;
}

export function ErrorState({
  title = "Unable to load data",
  error,
  onRetry,
}: ErrorStateProps) {
  const isApi = error instanceof ApiClientError;
  const message = isApi
    ? error.message
    : error instanceof Error
      ? error.message
      : "An unexpected error occurred while communicating with the API.";
  const errorCode = isApi ? error.errorCode : null;

  return (
    <div
      role="alert"
      className="rounded-lg border border-rose-200 bg-rose-50/70 px-4 py-4 text-rose-950"
    >
      <div className="flex items-start gap-3">
        <AlertCircle
          className="mt-0.5 h-5 w-5 shrink-0 text-rose-700"
          aria-hidden="true"
        />
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="text-sm font-semibold">{title}</h3>
            {errorCode ? (
              <span className="font-mono-code rounded bg-rose-100 px-1.5 py-0.5 text-xs text-rose-800">
                {errorCode}
              </span>
            ) : null}
          </div>
          <p className="mt-1 text-sm text-rose-900">{message}</p>
          {onRetry ? (
            <button
              type="button"
              onClick={onRetry}
              className="mt-3 inline-flex items-center gap-1.5 rounded-md border border-rose-300 bg-white px-3 py-1.5 text-xs font-medium text-rose-900 transition-colors hover:bg-rose-100"
            >
              <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
              Retry request
            </button>
          ) : null}
        </div>
      </div>
    </div>
  );
}
