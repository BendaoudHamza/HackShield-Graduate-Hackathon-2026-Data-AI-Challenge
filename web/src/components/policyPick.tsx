// The contract picker's list, shared by the form and the chat: policies grouped by formula
// ("Tous risques", "Dommages collision", "Au tiers") with what the formula covers said once in the
// group header; each option is "Contrat auto n° 1" plus what differs (deductible, start date) and the
// real reference in grey. The value is always the POL-* reference (or the typed text, or "unknown").
import { CLIENT_TEXTS, type Lang } from '../i18n';
import { POLICY_NO_TEXT, UNKNOWN_POLICY, policyFromText } from '../pages/claimDraft';
import type { Policy } from '../types';

/** One row of the list. Group headers are disabled items: shown, never selected or highlighted. */
export interface PickItem {
  kind: 'header' | 'policy' | 'custom' | 'unknown';
  /** policy: the POL-* reference; custom: the typed text; unknown: UNKNOWN_POLICY; header: the formula */
  value: string;
  disabled?: boolean;
}

/** Does `policy` match what the client typed? A number matches the display number exactly ("3" is
 * only n° 3); text starting with "POL" matches the reference; other text matches the names. */
export function policyMatches(policy: Policy, typed: string, lang: Lang): boolean {
  const v = typed.trim().toLowerCase();
  if (!v) return true;
  if (/^\d+$/.test(v) || POLICY_NO_TEXT.test(v)) return policyFromText(v, [policy]) === policy.policy_id;
  if (v.startsWith('pol')) return policy.policy_id.toLowerCase().includes(v);
  return [policy.label[lang], policy.terms[lang], policy.coverage_text[lang]].some((s) => s?.toLowerCase().includes(v));
}

export function policyPick(policies: Policy[], lang: Lang, custom: string | null) {
  const t = CLIENT_TEXTS[lang];
  const byId = new Map(policies.map((p) => [p.policy_id, p]));
  const groups = new Map<string, Policy[]>();
  for (const p of policies) {
    const key = p.formula ?? '';
    groups.set(key, [...(groups.get(key) ?? []), p]);
  }
  const items: PickItem[] = [];
  for (const [formula, members] of groups) {
    if (formula) items.push({ kind: 'header', value: formula, disabled: true });
    items.push(...members.map((p): PickItem => ({ kind: 'policy', value: p.policy_id })));
  }
  if (custom) items.push({ kind: 'custom', value: custom });
  items.push({ kind: 'unknown', value: UNKNOWN_POLICY });

  const first = (formula: string) => groups.get(formula)?.[0];
  /** The text in the field once chosen: "Tous risques · Contrat auto n° 1". */
  const toString = (item: PickItem | null | undefined): string => {
    if (!item) return '';
    if (item.kind === 'unknown') return t.policyUnknown;
    if (item.kind === 'header') return first(item.value)?.formula_name[lang] ?? item.value;
    return byId.get(item.value)?.label[lang] ?? item.value;
  };
  const toElement = (item: PickItem) => {
    if (item.kind === 'header') {
      const p = first(item.value);
      return (
        <span className="vc-pick-group">
          <span className="vc-pick-group__name">{p?.formula_name[lang] ?? item.value}</span>
          {p?.coverage_text[lang] && <span className="vc-pick-group__covers">{p.coverage_text[lang]}</span>}
        </span>
      );
    }
    const p = item.kind === 'policy' ? byId.get(item.value) : undefined;
    if (!p) return <span className="vc-chat__pick-item">{toString(item)}</span>;
    return (
      <span className="vc-chat__pick-item vc-pick-option">
        <span>{[p.name[lang] ?? p.policy_id, p.terms[lang]].filter(Boolean).join(' · ')}</span>
        <span className="vc-chat__pick-note">{t.policyRef(p.policy_id)}</span>
      </span>
    );
  };
  const matches = (item: PickItem, typed: string): boolean => {
    if (!typed.trim() || item.kind === 'unknown') return true;
    if (items.some((i) => !i.disabled && toString(i) === typed)) return true; // a choice is shown: full list
    if (item.kind === 'header') return (groups.get(item.value) ?? []).some((p) => policyMatches(p, typed, lang));
    if (item.kind === 'custom') return item.value.toLowerCase().includes(typed.trim().toLowerCase());
    const p = byId.get(item.value);
    return !!p && policyMatches(p, typed, lang);
  };
  /** The item showing `value` (a reference, a typed text or UNKNOWN_POLICY). */
  const itemFor = (value: string | null | undefined) => items.find((i) => !i.disabled && i.value === value);
  /** The value for what is in the field: a chosen row, a number or reference typed, or the text. */
  const valueFor = (text: string): string => {
    const picked = items.find((i) => !i.disabled && toString(i) === text);
    return picked?.value ?? policyFromText(text, policies) ?? text.trim();
  };
  return { items, byId, toString, toElement, matches, itemFor, valueFor };
}
