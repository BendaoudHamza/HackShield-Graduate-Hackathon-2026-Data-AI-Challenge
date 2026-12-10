import {
  Accordion,
  AccordionItem,
  Button,
  Column,
  DatePicker,
  DatePickerInput,
  FileUploaderDropContainer,
  FileUploaderItem,
  Grid,
  InlineLoading,
  InlineNotification,
  NumberInput,
  ProgressIndicator,
  ComboBox,
  ProgressStep,
  Select,
  SelectItem,
  StructuredListBody,
  StructuredListCell,
  StructuredListRow,
  StructuredListWrapper,
  TextArea,
} from '@carbon/react';
import { ArrowLeft, ArrowRight, Document, Image as ImageIcon } from '@carbon/icons-react';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { api } from '../api';
import { AssistantPanel, ChatLauncher, takeAssistantRequest, type PanelState } from '../components/ChatBubble';
import { DemoDataTag, PageHeading, ProcessedLocally } from '../components/common';
import { VoiceStatementRecorder, useCapabilities } from '../components/voice';
import { isoDate } from '../format';
import { useFetch, useFocusHeading } from '../hooks';
import { CHAT_TEXTS, CLIENT_TEXTS, dateLang, eurLang, type ClientTexts, type Lang } from '../i18n';
import { href, navigate } from '../router';
import type { ChatDraft, ChatField, ChatState, ClaimItem, Policy } from '../types';
import {
  DEMO,
  EMPTY_FORM,
  INCIDENT_TYPES,
  MAX_FILES,
  MAX_PHOTOS,
  PHOTO_EXT,
  POLICY_TEXT,
  policyFromText,
  QUOTE_EXT,
  UNKNOWN_POLICY,
  demoQuote,
  fileError,
  fromChatDraft,
  isUntouchedDemo,
  toChatDraft,
  type Form,
} from './claimDraft';

export const DEMO_CLAIMS = ['CLM-SYN-001', 'CLM-SYN-002', 'CLM-SYN-003', 'CLM-SYN-004', 'PHO-001'];

type Errors = Partial<Record<'policyId' | 'date' | 'type' | 'description' | 'amount' | 'photos' | 'quote', string>>;
type FieldKey = keyof Errors;

/** Chat draft field -> form field (wrapper highlighted when the assistant fills it). */
const FORM_FIELD: Partial<Record<ChatField, FieldKey>> = {
  policy_id: 'policyId',
  incident_date: 'date',
  incident_type: 'type',
  description: 'description',
  declared_amount: 'amount',
  photos: 'photos',
  quote: 'quote',
};
const FILLED_MS = 1500;
const SYNC_DELAY_MS = 700;

/** Fields whose value the assistant changed between two states of the shared draft. */
function changedFields(before: ChatDraft | null, after: ChatDraft): ChatField[] {
  return (Object.keys(after) as ChatField[]).filter(
    (k) => JSON.stringify(before ? before[k] : k === 'photos' || k === 'damaged_parts' ? [] : null) !== JSON.stringify(after[k]),
  );
}

function validateDetails(t: ClientTexts, f: Form, policies: Policy[]): Errors {
  const e: Errors = {};
  const known = policies.some((p) => p.policy_id === f.policyId);
  if (!known && f.policyId !== UNKNOWN_POLICY && !POLICY_TEXT.test(f.policyId)) e.policyId = t.errPolicy;
  if (!f.date) e.date = t.errDate;
  else if (f.date > new Date()) e.date = t.errFuture;
  if (!INCIDENT_TYPES.includes(f.type)) e.type = t.errType;
  if (!f.description.trim()) e.description = t.errDescription;
  else if (f.description.length > 2000) e.description = t.errDescriptionLong;
  if (f.amount === '' || !Number.isFinite(f.amount) || f.amount <= 0) e.amount = t.errAmount;
  else if (f.amount > 1_000_000) e.amount = t.errAmountMax;
  return e;
}

/**
 * The policy field: the same type-ahead picker as the chat. Each policy reads "Tous risques · Contrat
 * auto n° 1" with its real reference in grey ("réf. POL-SYN-AUTO-001"), and "I don't know my number /
 * other policy" comes last. Typing the number ("1") or the full reference selects that policy; another
 * reference is kept as typed. The value is always the POL-* reference. The picker owns its text while
 * the client types; when the value changes from outside (the assistant, a reset) or the field is left
 * on a typed number, it is shown again with the policy's name.
 */
function PolicyField({
  lang,
  policies,
  value,
  onChange,
  invalidText,
  loading,
}: {
  lang: Lang;
  policies: Policy[];
  value: string;
  onChange: (value: string) => void;
  invalidText?: string;
  loading: boolean;
}) {
  const t = CLIENT_TEXTS[lang];
  // Values the picker itself sent: the page may render them a keystroke late, so all of them are
  // remembered until seen. Any other value came from outside and is shown with a fresh picker.
  const sent = useRef<string[]>([value]);
  const [mount, setMount] = useState({ key: 0, start: value });
  useEffect(() => {
    const at = sent.current.indexOf(value);
    if (at >= 0) {
      sent.current = sent.current.slice(at);
      return;
    }
    sent.current = [value];
    setMount((m) => ({ key: m.key + 1, start: value }));
  }, [value]);
  const ids = policies.map((p) => p.policy_id);
  const byId = new Map(policies.map((p) => [p.policy_id, p]));
  const custom = mount.start && !ids.includes(mount.start) && mount.start !== UNKNOWN_POLICY ? mount.start : null;
  const items = [...ids, ...(custom ? [custom] : []), UNKNOWN_POLICY];
  const label = (item: string | null | undefined) =>
    item === UNKNOWN_POLICY ? t.policyUnknown : ((item && byId.get(item)?.label[lang]) ?? item ?? '');
  const update = (v: string) => {
    sent.current = [...sent.current, v];
    onChange(v);
  };
  const known = byId.get(value);
  const chosen =
    value === UNKNOWN_POLICY
      ? t.policyUnknownHelp
      : known
        ? [known.description[lang], t.policyRef(known.policy_id)].filter(Boolean).join(' · ')
        : value && POLICY_TEXT.test(value)
          ? t.policyNotListedHelp
          : null;
  return (
    <div
      onBlur={(e) => {
        // Left on a typed number or reference ("1"): show the policy's name instead of what was typed.
        if (e.currentTarget.contains(e.relatedTarget as Node | null)) return;
        const input = e.currentTarget.querySelector('input');
        if (known && input && input.value !== label(value)) setMount((m) => ({ key: m.key + 1, start: value }));
      }}
    >
    <ComboBox<string>
      key={`${mount.key}-${lang}-${ids.length}`}
      id="field-policyId"
      className="vc-policy-pick"
      titleText={
        <span className="vc-label-with-tag">
          {t.policy}
          <DemoDataTag text={t.demoData} />
        </span>
      }
      placeholder={t.policyChoose}
      helperText={
        <>
          {chosen && <span className="vc-policy-pick__chosen">{chosen}</span>}
          <span>{t.policyDemoHelp}</span>
        </>
      }
      items={items}
      initialSelectedItem={items.includes(mount.start) ? mount.start : undefined}
      itemToString={label}
      itemToElement={(item) => (
        <span className="vc-chat__pick-item">
          <span>{label(item)}</span>
          {byId.has(item) && <span className="vc-chat__pick-note">{t.policyRef(item)}</span>}
        </span>
      )}
      shouldFilterItem={({ item, inputValue }) =>
        !inputValue ||
        items.some((i) => label(i) === inputValue) ||
        item === UNKNOWN_POLICY ||
        policyFromText(inputValue, policies) === item ||
        label(item).toLowerCase().includes(inputValue.toLowerCase()) ||
        item.toLowerCase().includes(inputValue.toLowerCase())
      }
      allowCustomValue
      onChange={({ selectedItem }) => {
        if (selectedItem && selectedItem !== sent.current[sent.current.length - 1]) update(selectedItem);
      }}
      onInputChange={(text) => {
        // A choice from the list shows its label (picking the same item again sends no onChange).
        const picked = items.find((i) => label(i) === text);
        const typed = text.trim();
        const next = picked ?? policyFromText(typed, policies) ?? typed;
        if (next !== sent.current[sent.current.length - 1]) update(next);
      }}
      invalid={!!invalidText}
      invalidText={invalidText}
      disabled={loading}
    />
    </div>
  );
}

function Preview({ file, label }: { file: File; label: string }) {
  const url = useMemo(() => URL.createObjectURL(file), [file]);
  useEffect(() => () => URL.revokeObjectURL(url), [url]);
  return (
    <figure className="vc-preview">
      <img src={url} alt={label} />
      <figcaption>{file.name}</figcaption>
    </figure>
  );
}

/** Demo claims as links: the incident title (from the API's one FR/EN table), then the claim number in grey. */
export function DemoClaimLinks({ lang, current }: { lang: Lang; current?: string | null }) {
  const t = CLIENT_TEXTS[lang];
  const claims = useFetch<ClaimItem[]>('/api/claims');
  const titles = new Map((claims.data ?? []).map((c) => [c.claim_ref, c.title[lang]]));
  return (
    <ul className="vc-demo-links">
      {DEMO_CLAIMS.map((ref) => (
        <li key={ref}>
          <a href={href('client', 'claim', ref)} aria-current={ref === current ? 'page' : undefined}>
            <span className="vc-demo-links__title">{titles.get(ref) ?? t.claimNo(ref)}</span>
            {titles.has(ref) && <span className="vc-demo-links__ref">{t.claimNo(ref)}</span>}
          </a>
        </li>
      ))}
    </ul>
  );
}

/**
 * Demo claims in a collapsed accordion (closed on every page load), with the demo-data tag in its
 * title. Same list as the cards it replaces; "children" adds extra actions under the list.
 */
export function DemoClaimsPanel({
  lang,
  title,
  help,
  current,
  children,
}: {
  lang: Lang;
  title: string;
  help?: string;
  current?: string | null;
  children?: React.ReactNode;
}) {
  const t = CLIENT_TEXTS[lang];
  return (
    <Accordion align="start" className="vc-demo-panel" key={current ?? 'none'}>
      <AccordionItem
        open={false}
        title={
          <span className="vc-accordion-title">
            <span>{title}</span>
            <DemoDataTag text={t.demoData} />
          </span>
        }
      >
        {help && (
          <p className="vc-helper" style={{ marginBottom: '1rem' }}>
            {help}
          </p>
        )}
        <DemoClaimLinks lang={lang} current={current} />
        {children}
      </AccordionItem>
    </Accordion>
  );
}

export default function ClientHome({ lang }: { lang: Lang }) {
  const t = CLIENT_TEXTS[lang];
  const c = CHAT_TEXTS[lang];
  const policies = useFetch<Policy[]>('/api/policies');
  const [step, setStep] = useState(0);
  const [form, setForm] = useState<Form>({ ...DEMO, description: t.demoDescription });
  const [photos, setPhotos] = useState<File[]>([]);
  const [quote, setQuote] = useState<File | null>(null);
  const [audio, setAudio] = useState<{ file: File; seconds: number } | null>(null); // optional voice statement
  const caps = useCapabilities();
  const [errors, setErrors] = useState<Errors>({});
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [demoPhotoState, setDemoPhotoState] = useState<'idle' | 'loading' | 'missing'>('idle');
  // Chat assistant (floating panel): same draft as the form (form, photos, quote above); the API keeps
  // the conversation. Closing the panel keeps it until the claim is sent or the page reloads.
  const [panel, setPanel] = useState<PanelState>('closed');
  const [chat, setChat] = useState<ChatState | null>(null);
  const [filled, setFilled] = useState<FieldKey[]>([]); // highlighted for FILLED_MS
  const [filledNote, setFilledNote] = useState(''); // screen-reader announcement
  const launcherRef = useRef<HTMLButtonElement>(null);
  const lastSynced = useRef(''); // the draft (JSON) the server already has
  const [chatBusy, setChatBusy] = useState(false);
  const [chatError, setChatError] = useState<string | null>(null);
  const headingRef = useFocusHeading(null);
  const stepHeading = useRef<HTMLHeadingElement>(null);
  const firstRender = useRef(true);

  useEffect(() => {
    if (firstRender.current) {
      firstRender.current = false;
      return;
    }
    stepHeading.current?.focus();
  }, [step]);

  // Keep the demo description in the chosen language while the user has not edited it.
  useEffect(() => {
    setForm((f) =>
      Object.values(CLIENT_TEXTS).some((x) => x.demoDescription === f.description) ? { ...f, description: t.demoDescription } : f,
    );
    setErrors({});
  }, [t]);

  const policy = policies.data?.find((p) => p.policy_id === form.policyId);
  const set = <K extends keyof Form>(key: K, value: Form[K]) => {
    setForm((f) => ({ ...f, [key]: value }));
    setErrors((e) => ({ ...e, [key]: undefined }));
  };

  const addPhotos = (files: File[]) => {
    const bad = files.map((f) => fileError(t, f, PHOTO_EXT, t.kindPhotos)).find(Boolean);
    const next = [...photos, ...files.filter((f) => !fileError(t, f, PHOTO_EXT, t.kindPhotos))];
    let message = bad ?? undefined;
    if (next.length > MAX_PHOTOS) message = t.maxPhotos(MAX_PHOTOS);
    setPhotos(next.slice(0, MAX_PHOTOS));
    setErrors((e) => ({ ...e, photos: message }));
  };

  const addDemoPhoto = async () => {
    setDemoPhotoState('loading');
    try {
      const res = await fetch('/api/demo-photo');
      if (!res.ok) throw new Error();
      const blob = await res.blob();
      addPhotos([new File([blob], 'demo-photo.jpg', { type: 'image/jpeg' })]);
      setDemoPhotoState('idle');
    } catch {
      setDemoPhotoState('missing');
    }
  };

  const setQuoteFile = (file: File | null) => {
    if (!file) {
      setQuote(null);
      return;
    }
    const bad = fileError(t, file, QUOTE_EXT, t.kindQuote);
    setErrors((e) => ({ ...e, quote: bad ?? undefined }));
    if (!bad) setQuote(file);
  };

  // A chat answer fills the form live: only the fields the assistant changed are written (the client
  // may be typing in another one), each briefly highlighted and announced to screen readers.
  const applyChat = (state: ChatState, how: 'answer' | 'start') => {
    const before = chatRef.current?.draft ?? null;
    setChat(state);
    const changed = changedFields(before, state.draft);
    if (!changed.length) return;
    const next = fromChatDraft(state.draft);
    const keys = changed.map((f) => FORM_FIELD[f]).filter((k): k is FieldKey => !!k);
    setForm((f) => {
      const out = { ...f };
      for (const k of keys) if (k in next) (out as Record<string, unknown>)[k] = next[k as keyof Form];
      lastSynced.current = JSON.stringify(toChatDraft(out, draftRef.current.photos, draftRef.current.quote));
      return out;
    });
    setErrors((e) => Object.fromEntries(Object.entries(e).filter(([k]) => !keys.includes(k as FieldKey))));
    if (before?.photos.length && !state.draft.photos.length) setPhotos([]);
    if (before?.quote && !state.draft.quote) setQuote(null);
    if (how === 'answer') {
      setFilled(keys);
      setFilledNote(c.filledLive(changed.map((f) => c.fields[f])));
    }
  };

  useEffect(() => {
    if (!filled.length) return;
    const timer = window.setTimeout(() => setFilled([]), FILLED_MS);
    return () => window.clearTimeout(timer);
  }, [filled]);
  const filledClass = (key: FieldKey) => (filled.includes(key) ? 'vc-filled' : undefined);

  const callChat = async (call: () => Promise<ChatState>, how: 'answer' | 'start' = 'answer'): Promise<ChatState | null> => {
    setChatBusy(true);
    setChatError(null);
    try {
      const state = await call();
      applyChat(state, how);
      return state;
    } catch (err) {
      setChatError((err as Error).message);
      return null;
    } finally {
      setChatBusy(false);
    }
  };

  // Opening the assistant the first time starts the session with the form's answers (an untouched demo
  // prefill is cleared: the assistant starts from an empty claim); a language change resumes it.
  const chatRef = useRef<ChatState | null>(null);
  chatRef.current = chat;
  const draftRef = useRef({ form, photos, quote });
  draftRef.current = { form, photos, quote };
  const shown = panel !== 'closed';
  useEffect(() => {
    const current = chatRef.current;
    if (current ? current.lang === lang : !shown) return;
    const d = draftRef.current;
    const untouched = !current && isUntouchedDemo(d.form, d.photos, d.quote);
    if (untouched) setForm(EMPTY_FORM);
    const draft = untouched ? null : toChatDraft(d.form, d.photos, d.quote);
    lastSynced.current = JSON.stringify(draft ?? toChatDraft(EMPTY_FORM, [], null));
    void callChat(() => api.post<ChatState>('/api/chat/start', { lang, session_id: current?.session_id ?? null, draft }), 'start');
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [shown, lang]);

  // The client types in the form while the assistant is open: the chat's draft follows (no message,
  // except the next question when the form just answered the open one).
  const sessionId = chat?.session_id;
  useEffect(() => {
    if (!sessionId) return;
    const draft = toChatDraft(form, photos, quote);
    const json = JSON.stringify(draft);
    if (json === lastSynced.current) return;
    const timer = window.setTimeout(() => {
      lastSynced.current = json;
      api
        .post<ChatState>('/api/chat/sync', { session_id: sessionId, lang, draft })
        .then((state) => setChat(state))
        .catch(() => {
          lastSynced.current = ''; // try again on the next change
        });
    }, SYNC_DELAY_MS);
    return () => window.clearTimeout(timer);
  }, [form, photos, quote, sessionId, lang]);

  // "Mon dossier" sent the client here with the launcher: open the assistant on a new declaration.
  useEffect(() => {
    if (takeAssistantRequest()) setPanel('open');
  }, []);

  const closePanel = useCallback(() => {
    setPanel('closed');
    window.requestAnimationFrame(() => launcherRef.current?.focus());
  }, []);

  const chatSend = (text: string, dictated: boolean) => {
    if (!chat) return;
    void callChat(() => api.post<ChatState>('/api/chat/message', { session_id: chat.session_id, text, lang, dictated }));
  };

  const chatFiles = async (kind: 'photo' | 'quote', files: File[]) => {
    if (!chat) return;
    let count = photos.length;
    for (const file of files) {
      const bad = fileError(t, file, kind === 'photo' ? PHOTO_EXT : QUOTE_EXT, kind === 'photo' ? t.kindPhotos : t.kindQuote);
      if (bad) {
        setChatError(bad);
        return;
      }
      if (kind === 'photo' && count >= MAX_PHOTOS) {
        setChatError(t.maxPhotos(MAX_PHOTOS));
        return;
      }
      const body = new FormData();
      body.append('session_id', chat.session_id);
      body.append('kind', kind);
      body.append('lang', lang);
      body.append('file', file, file.name);
      const state = await callChat(() => api.postForm<ChatState>('/api/chat/upload', body));
      if (!state) return;
      if (kind === 'photo') {
        setPhotos((ps) => [...ps, file]);
        count += 1;
      } else setQuote(file);
    }
  };

  const chatDemoPhoto = async () => {
    try {
      const res = await fetch('/api/demo-photo');
      if (!res.ok) throw new Error();
      const blob = await res.blob();
      setDemoPhotoState('idle');
      await chatFiles('photo', [new File([blob], 'demo-photo.jpg', { type: 'image/jpeg' })]);
    } catch {
      setDemoPhotoState('missing');
    }
  };

  // "Vérifier et envoyer" in the chat: the panel is minimised and the form opens on its summary step.
  // Nothing is sent until the client clicks "Envoyer" there.
  const review = () => {
    setPanel('minimised');
    setStep(t.steps.length - 1);
  };

  const next = () => {
    if (step === 0) {
      const e = validateDetails(t, form, policies.data ?? []);
      setErrors(e);
      if (Object.keys(e).length) {
        document.getElementById(`field-${Object.keys(e)[0]}`)?.focus();
        return;
      }
    }
    setStep((s) => Math.min(s + 1, t.steps.length - 1));
  };

  const submit = async () => {
    const e = validateDetails(t, form, policies.data ?? []);
    if (Object.keys(e).length) {
      setErrors(e);
      setStep(0);
      return;
    }
    if (photos.length + (quote ? 1 : 0) > MAX_FILES) {
      setSubmitError(t.maxFiles(MAX_FILES));
      return;
    }
    const body = new FormData();
    body.append('policy_id', form.policyId);
    body.append('incident_date', isoDate(form.date!));
    body.append('incident_type', form.type);
    body.append('description', form.description.trim());
    body.append('declared_amount', String(form.amount));
    photos.forEach((p) => body.append('photos', p, p.name));
    if (quote) body.append('estimate', quote, quote.name);
    if (audio && caps.voice) body.append('audio', audio.file, audio.file.name);
    if (chat) body.append('chat_session_id', chat.session_id); // filed with the assistant: keep the conversation
    setSubmitting(true);
    setSubmitError(null);
    try {
      const res = await api.postForm<{ claim_ref: string }>('/api/submit', body);
      try {
        window.localStorage.setItem('vc.lastClaim', res.claim_ref);
      } catch {
        /* storage unavailable: the URL still carries the claim */
      }
      navigate('client', 'claim', res.claim_ref);
    } catch (err) {
      setSubmitError((err as Error).message);
    } finally {
      setSubmitting(false);
    }
  };

  const detailErrors = ['policyId', 'date', 'type', 'description', 'amount'].some((k) => errors[k as keyof Errors]);

  return (
    <Grid condensed={false} narrow className="vc-client-page">
      <Column sm={4} md={8} lg={11}>
        <PageHeading headingRef={headingRef}>{t.fileClaim}</PageHeading>
        <p className="vc-lead">{t.lead}</p>
        <p className="vc-helper vc-assistant-hint">{c.assistantHint}</p>
        <p className="cds--visually-hidden" aria-live="polite">
          {filledNote}
        </p>

        <>
            <div className="vc-progress">
              <ProgressIndicator currentIndex={step} spaceEqually>
                {t.steps.map((label, i) => (
                  <ProgressStep
                    key={label}
                    label={label}
                    complete={i < step}
                    current={i === step}
                    invalid={i === 0 && step === 0 && detailErrors}
                    description={t.stepOf(i + 1, t.steps.length, label)}
                  />
                ))}
              </ProgressIndicator>
            </div>

            <section className="vc-card vc-card--accent" aria-labelledby="step-title">
              <div className="vc-spread" style={{ marginBottom: '1.5rem' }}>
                <h2 className="vc-section-title" id="step-title" tabIndex={-1} ref={stepHeading} style={{ margin: 0 }}>
                  {t.steps[step]}
                </h2>
                <DemoDataTag text={t.demoData} />
              </div>

              {step === 0 && (
                <div className="vc-form-stack">
                  <p className="vc-helper">{t.prefilled}</p>
                  <div className={filledClass('policyId')}>
                  <PolicyField
                    lang={lang}
                    policies={policies.data ?? []}
                    value={form.policyId}
                    onChange={(v) => set('policyId', v)}
                    invalidText={errors.policyId}
                    loading={policies.loading}
                  />
                  </div>
                  <div className={filledClass('date')}>
                  <DatePicker
                    key={lang}
                    datePickerType="single"
                    dateFormat="d/m/Y"
                    locale={lang}
                    maxDate={new Date().toLocaleDateString('en-GB')}
                    value={form.date ?? undefined}
                    onChange={(dates: Date[]) => set('date', dates[0] ?? null)}
                  >
                    <DatePickerInput
                      id="field-date"
                      labelText={t.date}
                      placeholder={t.datePlaceholder}
                      helperText={t.dateHelp}
                      invalid={!!errors.date}
                      invalidText={errors.date}
                    />
                  </DatePicker>
                  </div>
                  <div className={filledClass('type')}>
                  <Select
                    id="field-type"
                    labelText={t.type}
                    value={form.type}
                    onChange={(e) => set('type', e.target.value)}
                    invalid={!!errors.type}
                    invalidText={errors.type}
                  >
                    <SelectItem value="" text={t.typeChoose} />
                    {INCIDENT_TYPES.map((v) => (
                      <SelectItem key={v} value={v} text={t.types[v]} />
                    ))}
                  </Select>
                  </div>
                  <div className={filledClass('description')}>
                  <TextArea
                    id="field-description"
                    labelText={t.description}
                    helperText={t.descriptionHelp}
                    rows={4}
                    maxCount={2000}
                    enableCounter
                    value={form.description}
                    onChange={(e) => set('description', e.target.value)}
                    invalid={!!errors.description}
                    invalidText={errors.description}
                  />
                  </div>
                  <div className={filledClass('amount')}>
                  <NumberInput
                    id="field-amount"
                    label={t.amount}
                    helperText={t.amountHelp}
                    min={0}
                    max={1_000_000}
                    step={50}
                    allowEmpty
                    value={form.amount}
                    onChange={(_e, { value }) => set('amount', value === '' || value === undefined ? '' : Number(value))}
                    invalid={!!errors.amount}
                    invalidText={errors.amount}
                  />
                  </div>
                </div>
              )}

              {step === 1 && (
                <div className={filledClass('photos')}>
                  <p className="vc-helper" style={{ marginBottom: '1rem' }}>
                    {t.photosHelp(MAX_PHOTOS)}
                  </p>
                  <FileUploaderDropContainer
                    id="field-photos"
                    accept={PHOTO_EXT}
                    multiple
                    labelText={t.photosDrop}
                    onAddFiles={(_e: unknown, { addedFiles }: { addedFiles: File[] }) => addPhotos(addedFiles)}
                  />
                  <div className="vc-row" style={{ marginTop: '1rem' }}>
                    <Button
                      kind="tertiary"
                      size="md"
                      renderIcon={ImageIcon}
                      onClick={addDemoPhoto}
                      disabled={demoPhotoState === 'loading' || photos.length >= MAX_PHOTOS}
                    >
                      {t.addDemoPhoto}
                    </Button>
                    {demoPhotoState === 'loading' && <InlineLoading description={t.loadingDemoPhoto} />}
                  </div>
                  {demoPhotoState === 'missing' && (
                    <InlineNotification kind="info" lowContrast hideCloseButton title={t.demoPhotoMissing} subtitle={t.demoPhotoMissingText} />
                  )}
                  {errors.photos && (
                    <InlineNotification kind="error" lowContrast hideCloseButton title={t.photoNotAdded} subtitle={errors.photos} role="alert" />
                  )}
                  {photos.length > 0 ? (
                    <>
                      <div style={{ marginTop: '1rem' }}>
                        {photos.map((p, i) => (
                          <FileUploaderItem
                            key={`${p.name}-${i}`}
                            name={p.name}
                            status="edit"
                            size="md"
                            iconDescription={t.remove(p.name)}
                            onDelete={() => setPhotos((ps) => ps.filter((_, j) => j !== i))}
                          />
                        ))}
                      </div>
                      <div className="vc-previews" role="group" aria-label={t.previews}>
                        {photos.map((p, i) => (
                          <Preview key={`${p.name}-${i}`} file={p} label={t.preview(p.name)} />
                        ))}
                      </div>
                    </>
                  ) : (
                    <p className="vc-helper" style={{ marginTop: '1rem' }}>
                      {t.noPhoto}
                    </p>
                  )}
                </div>
              )}

              {step === 2 && (
                <div className={filledClass('quote')}>
                  <p className="vc-helper" style={{ marginBottom: '1rem' }}>
                    {t.quoteHelp}
                  </p>
                  <FileUploaderDropContainer
                    id="field-quote"
                    accept={QUOTE_EXT}
                    labelText={t.quoteDrop}
                    onAddFiles={(_e: unknown, { addedFiles }: { addedFiles: File[] }) => setQuoteFile(addedFiles[0] ?? null)}
                  />
                  <div className="vc-row" style={{ marginTop: '1rem' }}>
                    <Button kind="tertiary" size="md" renderIcon={Document} onClick={() => setQuoteFile(demoQuote(form))}>
                      {t.demoQuote}
                    </Button>
                  </div>
                  {errors.quote && (
                    <InlineNotification kind="error" lowContrast hideCloseButton title={t.quoteNotAdded} subtitle={errors.quote} role="alert" />
                  )}
                  {quote && (
                    <div style={{ marginTop: '1rem' }}>
                      <FileUploaderItem name={quote.name} status="edit" size="md" iconDescription={t.remove(quote.name)} onDelete={() => setQuote(null)} />
                    </div>
                  )}
                  {caps.voice && <VoiceStatementRecorder lang={lang} audio={audio} onChange={setAudio} />}
                </div>
              )}

              {step === 3 && (
                <div>
                  <p className="vc-helper" style={{ marginBottom: '1rem' }}>
                    {t.reviewHelp}
                  </p>
                  <StructuredListWrapper aria-label={t.answers} isCondensed>
                    <StructuredListBody>
                      {[
                        [
                          t.policy,
                          form.policyId === UNKNOWN_POLICY
                            ? t.policyUnknown
                            : policy
                              ? `${policy.label[lang]} (${t.policyRef(policy.policy_id)})`
                              : form.policyId,
                        ],
                        [t.date, form.date ? dateLang(isoDate(form.date), lang) : '-'],
                        [t.type, t.types[form.type] ?? '-'],
                        [t.description_, form.description],
                        [t.amountClaimed, form.amount === '' ? '-' : eurLang(form.amount, lang)],
                        [t.photos, photos.length ? photos.map((p) => p.name).join(', ') : t.none],
                        [t.quote, quote ? quote.name : t.none],
                        ...(caps.voice ? [[c.voiceStatement, audio ? `${audio.file.name} (${audio.seconds} s)` : t.none]] : []),
                      ].map(([k, v]) => (
                        <StructuredListRow key={k}>
                          <StructuredListCell noWrap>{k}</StructuredListCell>
                          <StructuredListCell>{v}</StructuredListCell>
                        </StructuredListRow>
                      ))}
                    </StructuredListBody>
                  </StructuredListWrapper>
                  <ProcessedLocally text={t.processedLocally} />
                  {submitError && (
                    <InlineNotification kind="error" lowContrast hideCloseButton title={t.sendError} subtitle={submitError} role="alert" />
                  )}
                </div>
              )}

              <div className="vc-wizard-actions">
                {step > 0 && (
                  <Button kind="secondary" renderIcon={ArrowLeft} onClick={() => setStep((s) => s - 1)} disabled={submitting}>
                    {t.back}
                  </Button>
                )}
                {step < t.steps.length - 1 && (
                  <Button kind="primary" renderIcon={ArrowRight} onClick={next}>
                    {t.next}
                  </Button>
                )}
                {step === t.steps.length - 1 &&
                  (submitting ? (
                    <InlineLoading description={t.sending} />
                  ) : (
                    <Button kind="primary" onClick={submit}>
                      {t.send}
                    </Button>
                  ))}
              </div>
            </section>
        </>
      </Column>

      <Column sm={4} md={8} lg={5}>
        <DemoClaimsPanel lang={lang} title={t.loadDemo} help={t.loadDemoHelp} />
        <ProcessedLocally text={t.processedLocally} />
      </Column>

      <ChatLauncher lang={lang} launcherRef={launcherRef} hidden={panel !== 'closed'} inProgress={!!chat} onOpen={() => setPanel('open')} />
      <AssistantPanel
        lang={lang}
        state={panel}
        chat={chat}
        busy={chatBusy}
        voice={caps.voice}
        audio={audio}
        onAudio={setAudio}
        onMinimise={() => setPanel('minimised')}
        onExpand={() => setPanel('open')}
        onClose={closePanel}
        onReview={review}
        panel={{
          error: chatError,
          demoPhotoMissing: demoPhotoState === 'missing',
          policies: policies.data ?? [],
          defaultPolicy: form.policyId || DEMO.policyId,
          onSend: chatSend,
          onFiles: (kind, files) => void chatFiles(kind, files),
          onDemoPhoto: () => void chatDemoPhoto(),
          onDemoQuote: () => void chatFiles('quote', [demoQuote(form)]),
        }}
      />
    </Grid>
  );
}
