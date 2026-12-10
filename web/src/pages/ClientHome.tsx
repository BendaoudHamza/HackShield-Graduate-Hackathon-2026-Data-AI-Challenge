import {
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
import { eur, humanDate, isoDate } from '../format';
import { useFetch, useFocusHeading } from '../hooks';
import { navigate } from '../router';
import type { Policy } from '../types';

const MAX_BYTES = 10 * 1024 * 1024;
const MAX_FILES = 6;
const MAX_PHOTOS = 5; // 6 files in total, one of them the repair quote
const PHOTO_EXT = ['.jpg', '.jpeg', '.png'];
const QUOTE_EXT = ['.pdf', '.txt'];

const INCIDENT_TYPES = [
  { value: 'collision', label: 'Collision' },
  { value: 'glass', label: 'Broken glass' },
  { value: 'theft', label: 'Theft' },
  { value: 'mechanical_failure', label: 'Mechanical failure' },
];

export const DEMO_CLAIMS = [
  { ref: 'CLM-SYN-001', label: 'Rear-end collision', hint: 'Covered' },
  { ref: 'CLM-SYN-002', label: 'Claim with missing documents', hint: 'Needs more information' },
  { ref: 'CLM-SYN-003', label: 'Large side damage', hint: 'Checked by our team' },
  { ref: 'CLM-SYN-004', label: 'Engine breakdown', hint: 'Not covered' },
  { ref: 'PHO-001', label: 'Dented panel with a photo', hint: 'Photo analysed' },
];

// Prefilled values: demo data, labelled as such in the form.
const DEMO = {
  policyId: 'POL-SYN-AUTO-001',
  date: new Date(2026, 9, 14),
  type: 'collision',
  description: 'Another car hit me at a traffic light. One panel at the back is dented.',
  amount: 1200,
};

interface Form {
  policyId: string;
  date: Date | null;
  type: string;
  description: string;
  amount: number | '';
}

type Errors = Partial<Record<'policyId' | 'date' | 'type' | 'description' | 'amount' | 'photos' | 'quote', string>>;

const ext = (name: string) => (name.lastIndexOf('.') >= 0 ? name.slice(name.lastIndexOf('.')).toLowerCase() : '');

function fileError(file: File, allowed: string[], kind: string): string | null {
  if (!allowed.includes(ext(file.name))) return `${file.name}: ${kind} must be ${allowed.join(', ').toUpperCase()}.`;
  if (file.size > MAX_BYTES) return `${file.name} is larger than 10 MB.`;
  if (file.size === 0) return `${file.name} is empty.`;
  return null;
}

function validateDetails(f: Form, policies: Policy[]): Errors {
  const e: Errors = {};
  if (!policies.some((p) => p.policy_id === f.policyId)) e.policyId = 'Choose your policy number.';
  if (!f.date) e.date = 'Enter the date of the incident.';
  else if (f.date > new Date()) e.date = 'The date cannot be in the future.';
  if (!INCIDENT_TYPES.some((t) => t.value === f.type)) e.type = 'Choose what happened.';
  if (!f.description.trim()) e.description = 'Describe what happened in a few words.';
  else if (f.description.length > 2000) e.description = 'Use 2000 characters or fewer.';
  if (f.amount === '' || !Number.isFinite(f.amount) || f.amount <= 0)
    e.amount = 'Enter the amount you are claiming, in euros.';
  else if (f.amount > 1_000_000) e.amount = 'Enter an amount up to 1 000 000 EUR.';
  return e;
}

function demoQuote(f: Form): File {
  const issued = new Date((f.date ?? DEMO.date).getTime() + 2 * 86400000);
  const text = [
    'DOCUMENT SYNTHETIQUE - DEVIS DE REPARATION',
    'Reference: DEV-WEB-DEMO',
    'Vehicule: modele fictif VC-02',
    'Zone: pare-chocs arriere',
    `Montant total TTC: ${f.amount === '' ? DEMO.amount : f.amount} EUR`,
    `Date du devis: ${isoDate(issued)}`,
  ].join('\n');
  return new File([text], 'demo-repair-quote.txt', { type: 'text/plain' });
}

function Preview({ file }: { file: File }) {
  const url = useMemo(() => URL.createObjectURL(file), [file]);
  useEffect(() => () => URL.revokeObjectURL(url), [url]);
  return (
    <figure className="vc-preview">
      <img src={url} alt={`Preview of ${file.name}`} />
      <figcaption>{file.name}</figcaption>
    </figure>
  );
}

const STEPS = ['What happened', 'Photos', 'Repair quote', 'Review and submit'];

export default function ClientHome() {
  const policies = useFetch<Policy[]>('/api/policies');
  const [step, setStep] = useState(0);
  const [form, setForm] = useState<Form>({ ...DEMO });
  const [photos, setPhotos] = useState<File[]>([]);
  const [quote, setQuote] = useState<File | null>(null);
  const [errors, setErrors] = useState<Errors>({});
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [demoPhotoState, setDemoPhotoState] = useState<'idle' | 'loading' | 'missing'>('idle');
  const headingRef = useFocusHeading(null);
  const stepHeading = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    stepHeading.current?.focus();
  }, [step]);

  const policy = policies.data?.find((p) => p.policy_id === form.policyId);
  const set = <K extends keyof Form>(key: K, value: Form[K]) => {
    setForm((f) => ({ ...f, [key]: value }));
    setErrors((e) => ({ ...e, [key]: undefined }));
  };

  const addPhotos = (files: File[]) => {
    const bad = files.map((f) => fileError(f, PHOTO_EXT, 'photos')).find(Boolean);
    const next = [...photos, ...files.filter((f) => !fileError(f, PHOTO_EXT, 'photos'))];
    let message = bad ?? undefined;
    if (next.length > MAX_PHOTOS) message = `You can add up to ${MAX_PHOTOS} photos.`;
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
    const bad = fileError(file, QUOTE_EXT, 'the repair quote');
    setErrors((e) => ({ ...e, quote: bad ?? undefined }));
    if (!bad) setQuote(file);
  };

  const next = () => {
    if (step === 0) {
      const e = validateDetails(form, policies.data ?? []);
      setErrors(e);
      if (Object.keys(e).length) {
        const first = Object.keys(e)[0];
        document.getElementById(`field-${first}`)?.focus();
        return;
      }
    }
    setStep((s) => Math.min(s + 1, STEPS.length - 1));
  };

  const submit = async () => {
    const e = validateDetails(form, policies.data ?? []);
    if (Object.keys(e).length) {
      setErrors(e);
      setStep(0);
      return;
    }
    if (photos.length + (quote ? 1 : 0) > MAX_FILES) {
      setSubmitError(`You can send up to ${MAX_FILES} files.`);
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

  return (
    <Grid condensed={false} narrow>
      <Column sm={4} md={8} lg={11}>
        <PageHeading headingRef={headingRef}>File a claim</PageHeading>
        <p className="vc-lead">
          Tell us what happened to your car. It takes about three minutes. You can go back to any step before you
          send your claim.
        </p>
        <div className="vc-progress">
          <ProgressIndicator currentIndex={step} spaceEqually>
            {STEPS.map((label, i) => (
              <ProgressStep
                key={label}
                label={label}
                complete={i < step}
                current={i === step}
                invalid={i === 0 && step === 0 && Object.values(errors).some(Boolean) && !errors.photos && !errors.quote}
                description={`Step ${i + 1} of ${STEPS.length}: ${label}`}
              />
            ))}
          </ProgressIndicator>
        </div>

        <section className="vc-card vc-card--accent" aria-labelledby="step-title">
          <div className="vc-spread" style={{ marginBottom: '1.5rem' }}>
            <h2 className="vc-section-title" id="step-title" tabIndex={-1} ref={stepHeading} style={{ margin: 0 }}>
              {STEPS[step]}
            </h2>
            <DemoDataTag />
          </div>

          {step === 0 && (
            <div className="vc-form-stack">
              <p className="vc-helper">The form is prefilled with demo data. You can change any field.</p>
              <Select
                id="field-policyId"
                labelText="Policy number"
                helperText={
                  policy
                    ? `${policy.product}, cover from ${humanDate(policy.effective_from)} to ${humanDate(policy.effective_to)}`
                    : 'Choose one of the demo policies'
                }
                value={form.policyId}
                onChange={(e) => set('policyId', e.target.value)}
                invalid={!!errors.policyId}
                invalidText={errors.policyId}
                disabled={policies.loading}
              >
                <SelectItem value="" text="Choose a policy" />
                {(policies.data ?? []).map((p) => (
                  <SelectItem key={p.policy_id} value={p.policy_id} text={`${p.policy_id} (demo data)`} />
                ))}
              </Select>
              <DatePicker
                datePickerType="single"
                dateFormat="d/m/Y"
                maxDate={new Date().toLocaleDateString('en-GB')}
                value={form.date ?? undefined}
                onChange={(dates: Date[]) => set('date', dates[0] ?? null)}
              >
                <DatePickerInput
                  id="field-date"
                  labelText="Date of the incident"
                  placeholder="dd/mm/yyyy"
                  helperText="Format: day/month/year"
                  invalid={!!errors.date}
                  invalidText={errors.date}
                />
              </DatePicker>
              <Select
                id="field-type"
                labelText="What happened"
                value={form.type}
                onChange={(e) => set('type', e.target.value)}
                invalid={!!errors.type}
                invalidText={errors.type}
              >
                <SelectItem value="" text="Choose what happened" />
                {INCIDENT_TYPES.map((t) => (
                  <SelectItem key={t.value} value={t.value} text={t.label} />
                ))}
              </Select>
              <TextArea
                id="field-description"
                labelText="Describe what happened"
                helperText="Where it happened, which parts of the car are damaged."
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
                label="Amount you are claiming (EUR)"
                helperText="Usually the total of your repair quote."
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
                Add up to {MAX_PHOTOS} photos of the damage (JPG or PNG, 10 MB each). Photos from close up and from a
                few steps away help us most.
              </p>
              <FileUploaderDropContainer
                id="field-photos"
                accept={PHOTO_EXT}
                multiple
                labelText="Drag photos here or click to choose files"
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
                  Add the demo photo
                </Button>
                {demoPhotoState === 'loading' && <InlineLoading description="Loading the demo photo" />}
              </div>
              {demoPhotoState === 'missing' && (
                <InlineNotification
                  kind="info"
                  lowContrast
                  hideCloseButton
                  title="Demo photo not available"
                  subtitle="It needs the VehiDE images on this computer. You can add your own JPG or PNG instead."
                />
              )}
              {errors.photos && (
                <InlineNotification kind="error" lowContrast hideCloseButton title="Photo not added" subtitle={errors.photos} role="alert" />
              )}
              {photos.length > 0 && (
                <>
                  <div style={{ marginTop: '1rem' }}>
                    {photos.map((p, i) => (
                      <FileUploaderItem
                        key={`${p.name}-${i}`}
                        name={p.name}
                        status="edit"
                        size="md"
                        iconDescription={`Remove ${p.name}`}
                        onDelete={() => setPhotos((ps) => ps.filter((_, j) => j !== i))}
                      />
                    ))}
                  </div>
                  <div className="vc-previews" aria-label="Photo previews">
                    {photos.map((p, i) => (
                      <Preview key={`${p.name}-${i}`} file={p} />
                    ))}
                  </div>
                </>
              )}
              {photos.length === 0 && (
                <p className="vc-helper" style={{ marginTop: '1rem' }}>
                  No photo yet. You can still continue: we will ask for photos later if we need them.
                </p>
              )}
            </div>
          )}

          {step === 2 && (
            <div>
              <p className="vc-helper" style={{ marginBottom: '1rem' }}>
                Add the repair quote from your garage (PDF or text file, 10 MB at most).
              </p>
              <FileUploaderDropContainer
                id="field-quote"
                accept={QUOTE_EXT}
                labelText="Drag the repair quote here or click to choose a file"
                onAddFiles={(_e: unknown, { addedFiles }: { addedFiles: File[] }) => setQuoteFile(addedFiles[0] ?? null)}
              />
              <div className="vc-row" style={{ marginTop: '1rem' }}>
                <Button kind="tertiary" size="md" renderIcon={Document} onClick={() => setQuoteFile(demoQuote(form))}>
                  Use a demo repair quote
                </Button>
              </div>
              {errors.quote && (
                <InlineNotification kind="error" lowContrast hideCloseButton title="Quote not added" subtitle={errors.quote} role="alert" />
              )}
              {quote && (
                <div style={{ marginTop: '1rem' }}>
                  <FileUploaderItem
                    name={quote.name}
                    status="edit"
                    size="md"
                    iconDescription={`Remove ${quote.name}`}
                    onDelete={() => setQuote(null)}
                  />
                </div>
              )}
            </div>
          )}

          {step === 3 && (
            <div>
              <p className="vc-helper" style={{ marginBottom: '1rem' }}>
                Check your answers, then send your claim.
              </p>
              <StructuredListWrapper aria-label="Your answers" isCondensed>
                <StructuredListBody>
                  {[
                    ['Policy number', form.policyId],
                    ['Date of the incident', form.date ? humanDate(isoDate(form.date)) : '-'],
                    ['What happened', INCIDENT_TYPES.find((t) => t.value === form.type)?.label ?? '-'],
                    ['Description', form.description],
                    ['Amount claimed', form.amount === '' ? '-' : eur(form.amount)],
                    ['Photos', photos.length ? photos.map((p) => p.name).join(', ') : 'None'],
                    ['Repair quote', quote ? quote.name : 'None'],
                  ].map(([k, v]) => (
                    <StructuredListRow key={k}>
                      <StructuredListCell noWrap>{k}</StructuredListCell>
                      <StructuredListCell>{v}</StructuredListCell>
                    </StructuredListRow>
                  ))}
                </StructuredListBody>
              </StructuredListWrapper>
              <ProcessedLocally />
              {submitError && (
                <InlineNotification kind="error" lowContrast hideCloseButton title="We could not send your claim" subtitle={submitError} role="alert" />
              )}
            </div>
          )}

          <div className="vc-wizard-actions">
            {step > 0 && (
              <Button kind="secondary" renderIcon={ArrowLeft} onClick={() => setStep((s) => s - 1)} disabled={submitting}>
                Back
              </Button>
            )}
            {step < STEPS.length - 1 && (
              <Button kind="primary" renderIcon={ArrowRight} onClick={next}>
                Next
              </Button>
            )}
            {step === STEPS.length - 1 &&
              (submitting ? (
                <InlineLoading description="Sending and checking your claim..." />
              ) : (
                <Button kind="primary" onClick={submit}>
                  Send my claim
                </Button>
              ))}
          </div>
        </section>
      </Column>

      <Column sm={4} md={8} lg={5}>
        <aside className="vc-card" aria-labelledby="demo-title">
          <div className="vc-spread" style={{ marginBottom: '0.5rem' }}>
            <h2 className="vc-subtitle" id="demo-title" style={{ margin: 0 }}>
              Load a demo claim
            </h2>
            <DemoDataTag />
          </div>
          <p className="vc-helper" style={{ marginBottom: '1rem' }}>
            See what a policyholder sees for claims that were already sent.
          </p>
          <div className="vc-demo-buttons">
            {DEMO_CLAIMS.map((d) => (
              <Button key={d.ref} kind="tertiary" size="md" onClick={() => navigate('client', 'claim', d.ref)}>
                {d.label} ({d.ref})
              </Button>
            ))}
          </div>
        </aside>
        <ProcessedLocally />
      </Column>
    </Grid>
  );
}
