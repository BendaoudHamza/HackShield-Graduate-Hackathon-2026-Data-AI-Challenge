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
import { useEffect, useMemo, useRef, useState } from 'react';
import { api } from '../api';
import { DemoDataTag, PageHeading, ProcessedLocally } from '../components/common';
import { isoDate } from '../format';
import { useFetch, useFocusHeading } from '../hooks';
import { CLIENT_TEXTS, dateLang, eurLang, type ClientTexts, type Lang } from '../i18n';
import { href, navigate } from '../router';
import type { ClaimItem, Policy } from '../types';

const MAX_BYTES = 10 * 1024 * 1024;
const MAX_FILES = 6;
const MAX_PHOTOS = 5; // 6 files in total, one of them the repair quote
const PHOTO_EXT = ['.jpg', '.jpeg', '.png'];
const QUOTE_EXT = ['.pdf', '.txt'];
const INCIDENT_TYPES = ['collision', 'glass', 'theft', 'mechanical_failure'];

export const DEMO_CLAIMS = ['CLM-SYN-001', 'CLM-SYN-002', 'CLM-SYN-003', 'CLM-SYN-004', 'PHO-001'];

// Prefilled values: demo data, labelled as such in the form.
const DEMO = { policyId: 'POL-SYN-AUTO-001', date: new Date(2026, 9, 14), type: 'collision', amount: 1200 };

interface Form {
  policyId: string;
  date: Date | null;
  type: string;
  description: string;
  amount: number | '';
}

type Errors = Partial<Record<'policyId' | 'date' | 'type' | 'description' | 'amount' | 'photos' | 'quote', string>>;

const ext = (name: string) => (name.lastIndexOf('.') >= 0 ? name.slice(name.lastIndexOf('.')).toLowerCase() : '');

function fileError(t: ClientTexts, file: File, allowed: string[], kind: string): string | null {
  if (!allowed.includes(ext(file.name))) return t.errType_(file.name, kind, allowed.join(', ').toUpperCase());
  if (file.size > MAX_BYTES) return t.errBig(file.name);
  if (file.size === 0) return t.errEmpty(file.name);
  return null;
}

function validateDetails(t: ClientTexts, f: Form, policies: Policy[]): Errors {
  const e: Errors = {};
  if (!policies.some((p) => p.policy_id === f.policyId)) e.policyId = t.errPolicy;
  if (!f.date) e.date = t.errDate;
  else if (f.date > new Date()) e.date = t.errFuture;
  if (!INCIDENT_TYPES.includes(f.type)) e.type = t.errType;
  if (!f.description.trim()) e.description = t.errDescription;
  else if (f.description.length > 2000) e.description = t.errDescriptionLong;
  if (f.amount === '' || !Number.isFinite(f.amount) || f.amount <= 0) e.amount = t.errAmount;
  else if (f.amount > 1_000_000) e.amount = t.errAmountMax;
  return e;
}

function demoQuote(f: Form): File {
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
  const policies = useFetch<Policy[]>('/api/policies');
  const [step, setStep] = useState(0);
  const [form, setForm] = useState<Form>({ ...DEMO, description: t.demoDescription });
  const [photos, setPhotos] = useState<File[]>([]);
  const [quote, setQuote] = useState<File | null>(null);
  const [errors, setErrors] = useState<Errors>({});
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [demoPhotoState, setDemoPhotoState] = useState<'idle' | 'loading' | 'missing'>('idle');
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
    <Grid condensed={false} narrow>
      <Column sm={4} md={8} lg={11}>
        <PageHeading headingRef={headingRef}>{t.fileClaim}</PageHeading>
        <p className="vc-lead">{t.lead}</p>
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
              <Select
                id="field-policyId"
                labelText={t.policy}
                helperText={
                  policy
                    ? t.policyHelp(policy.product, dateLang(policy.effective_from, lang), dateLang(policy.effective_to, lang))
                    : t.policyChooseHelp
                }
                value={form.policyId}
                onChange={(e) => set('policyId', e.target.value)}
                invalid={!!errors.policyId}
                invalidText={errors.policyId}
                disabled={policies.loading}
              >
                <SelectItem value="" text={t.policyChoose} />
                {(policies.data ?? []).map((p) => (
                  <SelectItem key={p.policy_id} value={p.policy_id} text={`${p.policy_id} ${t.demoSuffix}`} />
                ))}
              </Select>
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
          )}

          {step === 1 && (
            <div>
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
            <div>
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
                    [t.policy, form.policyId],
                    [t.date, form.date ? dateLang(isoDate(form.date), lang) : '-'],
                    [t.type, t.types[form.type] ?? '-'],
                    [t.description_, form.description],
                    [t.amountClaimed, form.amount === '' ? '-' : eurLang(form.amount, lang)],
                    [t.photos, photos.length ? photos.map((p) => p.name).join(', ') : t.none],
                    [t.quote, quote ? quote.name : t.none],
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
      </Column>

      <Column sm={4} md={8} lg={5}>
        <DemoClaimsPanel lang={lang} title={t.loadDemo} help={t.loadDemoHelp} />
        <ProcessedLocally text={t.processedLocally} />
      </Column>
    </Grid>
  );
}
