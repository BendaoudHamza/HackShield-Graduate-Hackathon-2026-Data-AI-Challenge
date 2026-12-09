/**
 * Utilitaires de formatage (localisés selon la langue active fr/ar).
 */
import type { ClaimOut } from './types';

// --------------------------------------------------------- locale active
let locale = 'fr-FR';

/** Appelée par le LangProvider à chaque changement de langue. */
export function setFormattingLocale(lang: 'fr' | 'ar'): void {
  locale = lang === 'ar' ? 'ar-MA' : 'fr-FR';
  eurFormat = new Intl.NumberFormat(locale, {
    style: 'currency',
    currency: 'EUR',
    maximumFractionDigits: 0,
  });
}

// ------------------------------------------------------------ montants
let eurFormat = new Intl.NumberFormat('fr-FR', {
  style: 'currency',
  currency: 'EUR',
  maximumFractionDigits: 0,
});

export function fmtEur(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) return '—';
  return eurFormat.format(value);
}

/** Extrait le montant éligible mentionné dans une justification. */
export function extractAmountEur(text: string | null | undefined): number | null {
  if (!text) return null;
  const match = text.match(/([\d](?:[\d\s.,]*[\d])?)\s*(?:EUR|€)/i);
  if (!match) return null;
  const cleaned = match[1].replace(/[\s.]/g, '').replace(',', '.');
  const value = Number.parseFloat(cleaned);
  return Number.isFinite(value) ? value : null;
}

// -------------------------------------------------------------- dates
export function fmtDateTime(iso: string | null | undefined): string {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString(locale, {
    day: '2-digit',
    month: '2-digit',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

export function fmtDate(iso: string | null | undefined): string {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleDateString(locale, {
    day: '2-digit',
    month: 'long',
    year: 'numeric',
  });
}

export function fmtBytes(bytes: number | null | undefined): string {
  if (bytes === null || bytes === undefined) return '—';
  if (bytes < 1024) return `${bytes} o`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} Ko`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} Mo`;
}

export function fmtPercent(value: number | null | undefined, digits = 1): string {
  if (value === null || value === undefined || Number.isNaN(value)) return '—';
  return `${(value * 100).toFixed(digits)} %`;
}

export function fmtMs(ms: number | null | undefined): string {
  if (ms === null || ms === undefined) return '—';
  return `${ms.toLocaleString(locale)} ms`;
}

// ------------------------------------------------------- libellés FR
export const STATUS_LABELS: Record<string, string> = {
  received: 'Reçu',
  processing: 'En traitement',
  decided: 'Décidé',
  failed: 'Échec',
  needs_human_review: 'Revue humaine',
  closed: 'Clôturé',
};

export const DECISION_LABELS: Record<string, string> = {
  COVERED: 'Couvert',
  NOT_COVERED: 'Non couvert',
  HUMAN_REVIEW: 'Revue humaine',
};

export const ROUTE_LABELS: Record<string, string> = {
  automatic: 'Automatique',
  human_review: 'Revue humaine',
  fraud_review: 'Revue fraude',
};

export const DOC_STATUS_LABELS: Record<string, string> = {
  ok: 'OK',
  unreadable: 'Illisible',
  pending: 'En attente',
  error: 'Erreur',
};

export const SEVERITY_LABELS: Record<string, string> = {
  none: 'Aucune',
  light: 'Légère',
  moderate: 'Modérée',
  severe: 'Sévère',
  unknown: 'Inconnue',
};

export const DAMAGE_TYPE_LABELS: Record<string, string> = {
  none: 'Aucun dommage',
  dent: 'Bosse',
  scratch: 'Rayure',
  crack: 'Fissure',
  glass_break: 'Vitre brisée',
  multiple: 'Dommages multiples',
};

export const ANALYSIS_PATH_LABELS: Record<string, string> = {
  'synthetic-marker': 'Marqueur synthétique',
  'trained-classifier': 'Classifieur entraîné',
  'heuristic-fallback': 'Repli heuristique',
};

export const ERROR_STATE_LABELS: Record<string, string> = {
  invalid_input: 'Entrée invalide',
  low_quality: 'Qualité insuffisante',
  extraction_failed: 'Échec d’extraction',
  schema_violation: 'Violation du schéma',
};

export const SOURCE_TYPE_LABELS: Record<string, string> = {
  form: 'Déclaration',
  image: 'Image',
  pdf: 'PDF',
  audio: 'Audio',
  contract: 'Contrat',
  fraud: 'Fraude',
};

export const LEVEL_LABELS: Record<string, string> = {
  info: 'Info',
  warning: 'Avertissement',
  error: 'Erreur',
};

export const REVIEW_ACTION_LABELS: Record<string, string> = {
  approve_covered: 'Couverture approuvée',
  reject_not_covered: 'Refus de couverture',
  request_info: 'Pièce complémentaire demandée',
};

export function statusLabel(status: string): string {
  return STATUS_LABELS[status] ?? status;
}

export function decisionLabel(decision: string | null | undefined): string {
  if (!decision) return '—';
  return DECISION_LABELS[decision] ?? decision;
}

export function routeLabel(route: string | null | undefined): string {
  if (!route) return '—';
  return ROUTE_LABELS[route] ?? route;
}

// ------------------------------------------------------- scores fraude
export function fraudScoreColor(
  score: number | null | undefined,
): 'emerald' | 'amber' | 'rose' | 'slate' {
  if (score === null || score === undefined) return 'slate';
  if (score < 30) return 'emerald';
  if (score < 45) return 'amber';
  return 'rose';
}

export function fraudScoreHex(score: number | null | undefined): string {
  if (score === null || score === undefined) return '#64748b';
  if (score < 30) return '#10b981';
  if (score < 45) return '#f59e0b';
  return '#f43f5e';
}

/** Tri de confort : décisions les plus critiques d'abord. */
export function claimSortKey(c: ClaimOut): string {
  return c.created_at ?? '';
}
