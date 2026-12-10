"use client";

import { toFrench } from "@/lib/fr";

/**
 * Shows an API text in French when it is a known sentence, with the original kept:
 * as a tooltip by default, or visibly below when `quote` is set (contract clauses
 * are quotations and must stay readable as written).
 */
export function FrText({ text, quote = false }: { text: string | null | undefined; quote?: boolean }) {
  const t = toFrench(text);
  if (!t.translated) return <>{t.text}</>;
  return (
    <>
      <span lang="fr" title={quote ? undefined : `Texte d'origine : ${t.original}`}>
        {t.text}
      </span>
      {quote && (
        <span className="mt-1 block text-xs text-ink-faint">
          Texte d&apos;origine : <q lang="en">{t.original}</q>
        </span>
      )}
    </>
  );
}
