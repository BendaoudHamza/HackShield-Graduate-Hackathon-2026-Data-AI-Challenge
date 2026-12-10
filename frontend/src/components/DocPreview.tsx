import { useEffect, useState } from 'react';
import { api, ApiError } from '../api';
import { Spinner } from './Spinner';

export function DocImage({
  claimId,
  docId,
  bbox,
  width,
  height,
  alt,
  className = '',
  overlay = true,
}: {
  claimId: string;
  docId: string;
  bbox?: number[] | null;
  width?: number;
  height?: number;
  alt: string;
  className?: string;
  overlay?: boolean;
}) {
  const [url, setUrl] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let objectUrl: string | null = null;
    let cancelled = false;
    api
      .documentObjectUrl(claimId, docId)
      .then((u) => {
        if (cancelled) {
          URL.revokeObjectURL(u);
          return;
        }
        objectUrl = u;
        setUrl(u);
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setError(err instanceof ApiError ? err.message : 'Aperçu indisponible');
        }
      });
    return () => {
      cancelled = true;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [claimId, docId]);

  if (error) {
    return (
      <div
        className={`flex min-h-40 items-center justify-center rounded-xl border border-rose-500/30 bg-rose-500/10 p-4 text-sm font-medium text-rose-300 backdrop-blur-sm ${className}`}
      >
        <div className="flex flex-col items-center gap-2">
          <svg className="h-5 w-5" fill="none" viewBox="0 0 24 24" stroke="currentColor">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 8v4m0 4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
          </svg>
          {error}
        </div>
      </div>
    );
  }

  if (!url) {
    return (
      <div
        className={`flex min-h-40 items-center justify-center rounded-xl border border-slate-800/60 bg-slate-900/50 backdrop-blur-sm ${className}`}
      >
        <Spinner ariaLabel="Chargement de l'image" />
      </div>
    );
  }

  const hasBbox =
    overlay && !!bbox && bbox.length === 4 && bbox[2] > 0 && bbox[3] > 0 && !!width && !!height;

  return (
    <div className={`group relative overflow-hidden rounded-xl border border-slate-800/60 bg-slate-950/40 shadow-lg shadow-black/20 transition-all duration-300 hover:border-slate-700/60 ${className}`}>
      <img 
        src={url} 
        alt={alt} 
        className="h-auto w-full transition-transform duration-300 group-hover:scale-[1.02]" 
        loading="lazy" 
      />
      {hasBbox && (
        <>
          <div
            className="pointer-events-none absolute rounded-lg border-2 border-rose-500/80 bg-rose-500/10 shadow-lg shadow-rose-500/20 transition-opacity duration-300"
            style={{
              left: `${(bbox![0] / width) * 100}%`,
              top: `${(bbox![1] / height) * 100}%`,
              width: `${(bbox![2] / width) * 100}%`,
              height: `${(bbox![3] / height) * 100}%`,
            }}
            aria-label="Zone de dommage détectée"
          />
          <div
            className="pointer-events-none absolute rounded-lg border border-rose-400/40 bg-rose-400/5 animate-pulse"
            style={{
              left: `${(bbox![0] / width) * 100}%`,
              top: `${(bbox![1] / height) * 100}%`,
              width: `${(bbox![2] / width) * 100}%`,
              height: `${(bbox![3] / height) * 100}%`,
            }}
            aria-hidden
          />
        </>
      )}
    </div>
  );
}

export function DocThumb({ claimId, docId, alt }: { claimId: string; docId: string; alt: string }) {
  return <DocImage claimId={claimId} docId={docId} alt={alt} overlay={false} />;
}