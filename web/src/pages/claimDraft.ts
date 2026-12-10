// The claim draft shared by the form and the chat assistant, and the file checks both use.
import { isoDate } from '../format';
import { CLIENT_TEXTS, type ClientTexts } from '../i18n';
import type { ChatDraft, Policy } from '../types';

export const MAX_BYTES = 10 * 1024 * 1024;
export const MAX_FILES = 6;
export const MAX_PHOTOS = 5; // 6 files in total, one of them the repair quote
export const PHOTO_EXT = ['.jpg', '.jpeg', '.png'];
export const QUOTE_EXT = ['.pdf', '.txt'];
export const INCIDENT_TYPES = ['collision', 'glass', 'theft', 'mechanical_failure'];

// Prefilled values: demo data, labelled as such in the form.
export const DEMO = { policyId: 'POL-SYN-AUTO-001', date: new Date(2026, 9, 14), type: 'collision', amount: 1200 };

// "I don't know my number / other policy" (same value as the chat, vericlaim/chat/parse.py): the claim
// is sent without a policy and a claims handler finds it. A typed number that is not in the list is
// kept as typed when it looks like one.
export const UNKNOWN_POLICY = 'unknown';
export const POLICY_TEXT = /^[A-Za-z0-9][A-Za-z0-9 ._/-]{0,39}$/;

// The client's display number, typed alone: "1", "n° 1", "no. 1", "contrat 2" (api/i18n.py numbers).
export const POLICY_NO_TEXT = /^\s*(?:(?:contrat|policy)(?:\s+(?:auto|car))?\s*)?(?:n\s*[°º]|no\.?|num[ée]ro|number|#)?\s*(\d{1,3})\s*$/i;

/** The policy a client typed: its full reference (any case) or its display number; null otherwise. */
export function policyFromText(text: string, policies: Policy[]): string | null {
  const typed = text.trim();
  if (!typed) return null;
  const byRef = policies.find((p) => p.policy_id.toLowerCase() === typed.toLowerCase());
  if (byRef) return byRef.policy_id;
  const m = POLICY_NO_TEXT.exec(typed);
  const n = m ? Number(m[1]) : null;
  return policies.find((p) => p.number !== null && p.number === n)?.policy_id ?? null;
}

export interface Form {
  policyId: string;
  date: Date | null;
  type: string;
  description: string;
  amount: number | '';
}

export const EMPTY_FORM: Form = { policyId: '', date: null, type: '', description: '', amount: '' };

export const ext = (name: string) => (name.lastIndexOf('.') >= 0 ? name.slice(name.lastIndexOf('.')).toLowerCase() : '');

export function fileError(t: ClientTexts, file: File, allowed: string[], kind: string): string | null {
  if (!allowed.includes(ext(file.name))) return t.errType_(file.name, kind, allowed.join(', ').toUpperCase());
  if (file.size > MAX_BYTES) return t.errBig(file.name);
  if (file.size === 0) return t.errEmpty(file.name);
  return null;
}

export function demoQuote(f: Form): File {
  const issued = new Date((f.date ?? DEMO.date).getTime() + 2 * 86400000);
  const text = [
    'DOCUMENT SYNTHETIQUE - DEVIS DE REPARATION',
    'Reference: DEV-WEB-DEMO',
    'Vehicule: VC-02 (fictif)',
    'Zone: pare-chocs arriere',
    `Montant total TTC: ${f.amount === '' ? DEMO.amount : f.amount} EUR`,
    `Date du devis: ${isoDate(issued)}`,
  ].join('\n');
  return new File([text], 'demo-repair-quote.txt', { type: 'text/plain' });
}

/** The form still holds the untouched demo prefill (then the assistant starts from an empty draft). */
export function isUntouchedDemo(f: Form, photos: File[], quote: File | null): boolean {
  return (
    f.policyId === DEMO.policyId &&
    !!f.date &&
    f.date.getTime() === DEMO.date.getTime() &&
    f.type === DEMO.type &&
    f.amount === DEMO.amount &&
    Object.values(CLIENT_TEXTS).some((x) => x.demoDescription === f.description) &&
    photos.length === 0 &&
    quote === null
  );
}

/** Form state as the chat's draft (only what is filled in). */
export function toChatDraft(f: Form, photos: File[], quote: File | null): Partial<ChatDraft> {
  return {
    policy_id: f.policyId || null,
    incident_date: f.date ? isoDate(f.date) : null,
    description: f.description.trim() || null,
    incident_type: f.type || null,
    declared_amount: f.amount === '' ? null : f.amount,
    photos: photos.map((p) => p.name),
    quote: quote ? quote.name : null,
  };
}

/** The chat's draft written back into the form, so switching to the form keeps every answer. */
export function fromChatDraft(d: ChatDraft): Form {
  const [y, m, day] = (d.incident_date ?? '').split('-').map(Number);
  return {
    policyId: d.policy_id ?? '',
    date: d.incident_date ? new Date(y, m - 1, day) : null,
    type: d.incident_type ?? '',
    description: d.description ?? '',
    amount: d.declared_amount ?? '',
  };
}
