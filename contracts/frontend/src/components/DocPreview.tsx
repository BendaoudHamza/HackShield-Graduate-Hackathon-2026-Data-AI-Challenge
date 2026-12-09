/**
 * Aperçu d'une pièce image via blob authentifié (l'endpoint exige le Bearer,
 * donc fetch → blob → URL.createObjectURL — jamais de <img src> direct).
 * Affiche l'overlay bbox (rect rouge) si une zone est fournie.
 */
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
  /** [x, y, w, h] en pixels image */
  bbox?: number[] | null;
  /** dimensions de l'image analysée, pour convertir la bbox en % */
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
        className={`flex min-h-40 items-center justify-center rounded-lg border border-slate-800 bg-slate-900 p-4 text-xs text-slate-500 ${className}`}
      >
        {error}
      </div>
    );
  }

  if (!url) {
    return (
      <div
        className={`flex min-h-40 items-center justify-center rounded-lg border border-slate-800 bg-slate-900 ${className}`}
      >
        <Spinner ariaLabel="Chargement de l’image" />
      </div>
    );
  }

  const hasBbox =
    overlay && !!bbox && bbox.length === 4 && bbox[2] > 0 && bbox[3] > 0 && !!width && !!height;

  return (
    <div className={`relative overflow-hidden rounded-lg border border-slate-800 bg-slate-925 ${className}`}>
      <img src={url} alt={alt} className="h-auto w-full" loading="lazy" />
      {hasBbox && (
        <div
          className="pointer-events-none absolute rounded border-2 border-rose-500 bg-rose-500/10"
          style={{
            left: `${(bbox![0] / width) * 100}%`,
            top: `${(bbox![1] / height) * 100}%`,
            width: `${(bbox![2] / width) * 100}%`,
            height: `${(bbox![3] / height) * 100}%`,
          }}
          aria-label="Zone de dommage détectée"
        />
      )}
    </div>
  );
}

/** Variante sans overlay pour la liste des documents. */
export function DocThumb({ claimId, docId, alt }: { claimId: string; docId: string; alt: string }) {
  return <DocImage claimId={claimId} docId={docId} alt={alt} overlay={false} />;
}
