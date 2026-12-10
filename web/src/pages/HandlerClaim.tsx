import {
  Accordion,
  AccordionItem,
  Breadcrumb,
  BreadcrumbItem,
  Button,
  Column,
  Grid,
  InlineNotification,
  Link,
  Modal,
  RadioButton,
  RadioButtonGroup,
  StructuredListBody,
  StructuredListCell,
  StructuredListHead,
  StructuredListRow,
  StructuredListWrapper,
  Tag,
  TextArea,
} from '@carbon/react';
import {
  Checkmark,
  CheckmarkFilled,
  DocumentAdd,
  Edit,
  ErrorFilled,
  HelpFilled,
  WarningAltFilled,
  Launch,
} from '@carbon/icons-react';
import { useState } from 'react';
import { api } from '../api';
import {
  AiLabel,
  DemoDataTag,
  ErrorBlock,
  InfoTip,
  LoadingBlock,
  PageHeading,
} from '../components/common';
import { eur, humanDateTime, sentence } from '../format';
import { useEscape, useFetch, useFocusHeading } from '../hooks';
import { href } from '../router';
import type { Attachment, AuditEntry, ChatTranscript as Transcript, Check, Decision, HandlerView, VoiceStatement } from '../types';
import { CONFIDENCE_HELP } from './AuditControls';
import { DECISION_TEXT, ROUTE_TAG, StatusTag } from './HandlerQueue';

type Action = AuditEntry['action'];

const ACTION_TEXT: Record<Action, { title: string; verb: string; button: string }> = {
  approve: { title: 'Approve the system decision', verb: 'Approved', button: 'Approve' },
  override: { title: 'Override the system decision', verb: 'Overrode', button: 'Override' },
  request_documents: { title: 'Request documents from the policyholder', verb: 'Requested documents', button: 'Request documents' },
};

const CHECK_ICON: Record<Check['status'], { icon: typeof CheckmarkFilled; word: string; color: string }> = {
  pass: { icon: CheckmarkFilled, word: 'Passed', color: 'var(--cds-support-success)' },
  fail: { icon: ErrorFilled, word: 'Failed', color: 'var(--cds-support-error)' },
  warning: { icon: WarningAltFilled, word: 'Warning', color: 'var(--cds-support-warning)' },
  unknown: { icon: HelpFilled, word: 'Could not check', color: 'var(--cds-icon-secondary)' },
};

const BAND_TEXT = { low: 'Low', medium: 'Medium', high: 'High' } as const;

function Checklist({ checks }: { checks: Check[] }) {
  return (
    <ul className="vc-checklist">
      {checks.map((c) => {
        const { icon: Icon, word, color } = CHECK_ICON[c.status];
        return (
          <li key={c.label}>
            <Icon size={20} style={{ fill: color }} aria-hidden="true" />
            <div>
              <strong>{c.label}</strong>
              <span className="vc-sr-only"> ({word})</span>
              <div className="vc-helper">
                <span aria-hidden="true">{word} · </span>
                {c.detail}
              </div>
            </div>
          </li>
        );
      })}
    </ul>
  );
}

function RiskCard({ risk }: { risk: HandlerView['risk'] }) {
  const pct = (v: number) => `${Math.min(100, Math.max(0, v * 100))}%`;
  const high = risk.band === 'high';
  return (
    <section className={`vc-card ${high ? 'vc-card--danger' : ''}`} aria-labelledby="risk-title">
      <h2 className="vc-subtitle" id="risk-title">
        Risk indicators
      </h2>
      <InlineNotification
        kind="info"
        lowContrast
        hideCloseButton
        title={risk.note.split('.')[0] + '.'}
        subtitle={risk.note.split('.').slice(1).join('.').trim()}
      />
      <p style={{ marginTop: '1rem' }}>
        Risk level: <strong>{BAND_TEXT[risk.band]}</strong> (score {risk.score.toFixed(2)} out of 1)
      </p>
      <div
        className="vc-risk-bar"
        role="img"
        aria-label={`Risk score ${risk.score.toFixed(2)}. Medium from ${risk.thresholds.medium}, high from ${risk.thresholds.high}.`}
      >
        <div className="vc-risk-bar__fill" style={{ width: pct(risk.score), background: high ? 'var(--vc-danger)' : undefined }} />
        <div className="vc-risk-bar__mark" style={{ left: pct(risk.thresholds.medium) }} />
        <div className="vc-risk-bar__mark" style={{ left: pct(risk.thresholds.high) }} />
      </div>
      <div className="vc-risk-scale" aria-hidden="true">
        <span style={{ left: pct(risk.thresholds.medium) }}>medium {risk.thresholds.medium}</span>
        <span style={{ left: pct(risk.thresholds.high) }}>high {risk.thresholds.high}</span>
      </div>
      {risk.indicators.length === 0 ? (
        <p className="vc-helper" style={{ marginTop: '1rem' }}>
          No risk indicator was raised for this claim.
        </p>
      ) : (
        <ul className="vc-checklist" style={{ marginTop: '1rem' }}>
          {risk.indicators.map((i) => (
            <li key={i.name}>
              <WarningAltFilled size={20} style={{ fill: 'var(--cds-support-warning)' }} aria-hidden="true" />
              <div>
                <strong>{i.label}</strong>
                <div className="vc-helper">
                  {sentence(i.weight_text)}. {i.detail}
                </div>
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function ActionModal({
  action,
  view,
  onClose,
  onDone,
}: {
  action: Action | null;
  view: HandlerView;
  onClose: () => void;
  onDone: (entry: AuditEntry) => void;
}) {
  const [reason, setReason] = useState('');
  const [decision, setDecision] = useState<Decision | ''>('');
  const [touched, setTouched] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEscape(!!action && !busy, onClose);
  if (!action) return null;

  const reasonError = reason.trim().length < 3 ? 'Give a reason of at least 3 characters. It is stored in the audit log.' : null;
  const decisionError = action === 'override' && !decision ? 'Choose the new decision.' : null;

  const submit = async () => {
    setTouched(true);
    if (reasonError || decisionError) return;
    setBusy(true);
    setError(null);
    try {
      const entry = await api.post<AuditEntry>(`/api/claims/${encodeURIComponent(view.claim_ref)}/actions`, {
        action,
        reason: reason.trim(),
        new_decision: action === 'override' ? decision : null,
      });
      setReason('');
      setDecision('');
      setTouched(false);
      onDone(entry);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal
      open
      modalHeading={ACTION_TEXT[action].title}
      modalLabel={`Claim ${view.claim_id}`}
      primaryButtonText={busy ? 'Saving...' : ACTION_TEXT[action].button}
      secondaryButtonText="Cancel"
      primaryButtonDisabled={busy}
      onRequestClose={() => {
        setTouched(false);
        setError(null);
        onClose();
      }}
      onRequestSubmit={submit}
      size="sm"
    >
      <p style={{ marginBottom: '1rem' }}>
        System decision: <strong>{view.decision.decision_label}</strong> ({view.decision.route_label.toLowerCase()}). Your
        action is recorded in the audit log with your reason. It never changes what the system computed.
      </p>
      {action === 'override' && (
        <RadioButtonGroup
          legendText="New decision"
          name="new-decision"
          orientation="vertical"
          valueSelected={decision}
          onChange={(v) => setDecision(v as Decision)}
          invalid={touched && !!decisionError}
          invalidText={decisionError ?? undefined}
        >
          {(['covered', 'not_covered', 'undetermined'] as Decision[])
            .filter((d) => d !== view.decision.decision)
            .map((d) => (
              <RadioButton key={d} id={`decision-${d}`} value={d} labelText={DECISION_TEXT[d]} />
            ))}
        </RadioButtonGroup>
      )}
      <div style={{ marginTop: '1rem' }}>
        <TextArea
          id="action-reason"
          labelText="Reason (required)"
          helperText="Explain your decision in plain words. The policyholder never sees this text."
          rows={4}
          maxCount={1000}
          enableCounter
          value={reason}
          onChange={(e) => setReason(e.target.value)}
          invalid={touched && !!reasonError}
          invalidText={reasonError ?? undefined}
          data-modal-primary-focus
        />
      </div>
      {error && <InlineNotification kind="error" lowContrast hideCloseButton title="Not saved" subtitle={error} role="alert" />}
    </Modal>
  );
}

function AuditLog({ entries }: { entries: AuditEntry[] }) {
  if (!entries.length) return <p className="vc-helper">No action yet. Every action you take is listed here.</p>;
  return (
    <ol className="vc-checklist" aria-label="Audit log, oldest first">
      {entries.map((e, i) => (
        <li key={`${e.when}-${i}`}>
          <Checkmark size={20} aria-hidden="true" />
          <div>
            <strong>
              {ACTION_TEXT[e.action].verb}: {DECISION_TEXT[e.previous_decision]} → {DECISION_TEXT[e.new_decision]}
            </strong>
            <div className="vc-helper">
              {e.who} · {humanDateTime(e.when)}
            </div>
            <div style={{ marginTop: '0.25rem' }}>“{e.reason}”</div>
          </div>
        </li>
      ))}
    </ol>
  );
}

/**
 * The conversation the policyholder had with the claim assistant, collapsed by default. The
 * description in the summary is their own words from this chat; the assistant decided nothing.
 */
function ChatTranscript({ chat }: { chat: Transcript }) {
  return (
    <Accordion align="start" className="vc-transcript">
      <AccordionItem title="Conversation with the policyholder">
        <p className="vc-helper" style={{ marginBottom: '0.75rem' }}>
          Filed with the claim assistant ({chat.lang === 'fr' ? 'French' : 'English'}), sent on {humanDateTime(chat.submitted_at)}. The
          assistant only asked questions and checked formats; the policyholder confirmed every answer before sending.
          {chat.ai_assisted ? ' Some answers were read from their message by the local AI helper, then shown to them to check.' : ''}
          {chat.ai_fields_not_edited.length
            ? ` Values from the AI helper the policyholder kept unchanged: ${chat.ai_fields_not_edited.join(', ')}.`
            : ''}
        </p>
        <ol className="vc-transcript__list">
          {chat.transcript.map((m, i) => (
            <li key={i} className={`vc-transcript__item vc-transcript__item--${m.role}${m.kind !== 'message' ? ' vc-transcript__item--event' : ''}`}>
              <span className="vc-transcript__who">
                {m.role === 'client' ? 'Policyholder' : 'Assistant'}
                <span className="vc-muted"> · {humanDateTime(m.at)}</span>
                {m.dictated && <span className="vc-muted"> · dictated (speech-to-text, checked by the policyholder before sending)</span>}
                {m.ai_used && (
                  <AiLabel title="AI-assisted reply" text="The local language model read some fields from the policyholder's message; they were shown back for checking." />
                )}
              </span>
              <span className="vc-transcript__text">{m.text}</span>
            </li>
          ))}
        </ol>
      </AccordionItem>
    </Accordion>
  );
}

function clock(s: number): string {
  const whole = Math.floor(s);
  return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, '0')}`;
}

/**
 * The policyholder's voice statement: the recording, the note when it seems to differ from the
 * form, and the automatic transcript with timestamps (collapsed). Transcription can be wrong, so
 * the handler listens before relying on it; a difference only ever asks for this human check.
 */
function VoiceCard({ voice, attachments }: { voice: VoiceStatement[]; attachments: Attachment[] }) {
  return (
    <section className="vc-card" aria-labelledby="voice-title">
      <div className="vc-heading-row">
        <h2 className="vc-subtitle" id="voice-title">
          Voice statement
        </h2>
        <AiLabel
          title="Automatic transcription"
          text={`Speech-to-text on this computer (${voice[0]?.method ?? 'faster-whisper'}). It can mishear numbers and words: listen to the recording before relying on it.`}
        />
      </div>
      {voice.map((s) => {
        const file = attachments.find((a) => a.name === s.file && a.exists);
        return (
          <div key={s.file} className="vc-voice-handler">
            {s.note && (
              <InlineNotification kind="warning" lowContrast hideCloseButton title="Please listen to the recording" subtitle={s.note} />
            )}
            {s.quality === 'low' && (
              <InlineNotification
                kind="info"
                lowContrast
                hideCloseButton
                title="Unclear recording"
                subtitle="The transcription is too uncertain to compare with the form. Listen to the recording."
              />
            )}
            {s.quality === 'unavailable' && (
              <InlineNotification
                kind="info"
                lowContrast
                hideCloseButton
                title="Not transcribed"
                subtitle="Speech-to-text is not available on this server. Listen to the recording."
              />
            )}
            <p className="vc-helper">
              {s.file}
              {s.duration_s !== null && ` · ${clock(s.duration_s)}`}
              {s.language && ` · ${s.language === 'fr' ? 'French' : s.language === 'en' ? 'English' : s.language}`}
            </p>
            {file && <audio controls preload="metadata" src={file.url} aria-label={`Recording ${s.file}`} />}
            {s.segments.length > 0 && (
              <Accordion align="start" className="vc-transcript">
                <AccordionItem title="Automatic transcript with timestamps">
                  <ol className="vc-voice-handler__segments">
                    {s.segments.map((seg, i) => (
                      <li key={i}>
                        <span className="vc-muted vc-voice-handler__time">
                          {clock(seg.start)}–{clock(seg.end)}
                        </span>
                        <span>{seg.text}</span>
                        {seg.avg_logprob < -1 && <Tag type="warm-gray" size="sm">uncertain</Tag>}
                      </li>
                    ))}
                  </ol>
                </AccordionItem>
              </Accordion>
            )}
          </div>
        );
      })}
    </section>
  );
}

export default function HandlerClaim({ claimRef }: { claimRef: string }) {
  const view = useFetch<HandlerView>(`/api/claims/${encodeURIComponent(claimRef)}/handler-view`);
  const [action, setAction] = useState<Action | null>(null);
  const [saved, setSaved] = useState<AuditEntry | null>(null);
  const headingRef = useFocusHeading(claimRef);
  const v = view.data;

  const photos = v?.attachments.filter((a) => a.kind === 'image' && a.exists && a.readable) ?? [];
  const docs = v?.attachments.filter((a) => a.kind === 'document') ?? [];

  return (
    <>
      <Breadcrumb noTrailingSlash style={{ marginBottom: '1rem' }}>
        <BreadcrumbItem href={href('handler')}>Claims queue</BreadcrumbItem>
        <BreadcrumbItem href={href('handler', 'claim', claimRef)} isCurrentPage>
          {claimRef}
        </BreadcrumbItem>
      </Breadcrumb>
      <div className="vc-spread">
        <PageHeading headingRef={headingRef}>Claim {claimRef}</PageHeading>
        <div className="vc-row">
          {v && (
            <Tag type={ROUTE_TAG[v.decision.route].type} size="md">
              {ROUTE_TAG[v.decision.route].text}
            </Tag>
          )}
          {v && <StatusTag row={{ current: v.current, needs_human_decision: v.decision.needs_human_decision }} />}
          {v?.channel === 'assistant' && (
            <Tag type="teal" size="md">
              Filed via the assistant
            </Tag>
          )}
          <DemoDataTag />
        </div>
      </div>

      {view.loading && !v && <LoadingBlock label="Loading the claim..." />}
      {view.error && <ErrorBlock message={view.error} title="The claim could not be loaded" />}

      {v && (
        <Grid narrow>
          <Column sm={4} md={8} lg={10}>
            <section className="vc-card vc-card--accent" aria-labelledby="summary-title">
              <h2 className="vc-subtitle" id="summary-title">
                Summary
              </h2>
              <dl className="vc-dl">
                <dt>Reported by</dt>
                <dd>{sentence(v.summary.who)}</dd>
                <dt>What happened</dt>
                <dd>{sentence(v.summary.what)}</dd>
                <dt>When</dt>
                <dd>{v.summary.when ?? '-'}</dd>
                <dt>Description</dt>
                <dd>{v.summary.description ?? '-'}</dd>
                <dt>Amount claimed</dt>
                <dd>{eur(v.summary.declared_amount_eur)}</dd>
                <dt>Repair quote total</dt>
                <dd>{eur(v.summary.estimate_amount_eur)}</dd>
                <dt>Deductible</dt>
                <dd>{eur(v.summary.deductible_eur)}</dd>
                <dt>Policy</dt>
                <dd>
                  {v.summary.policy ?? '-'}
                  {v.summary.policy_number && (
                    <span className="vc-muted" title="The number the policyholder sees for this policy">
                      {' '}
                      (n° {v.summary.policy_number})
                    </span>
                  )}
                  {v.summary.policy_period && <span className="vc-muted"> · {v.summary.policy_period}</span>}
                </dd>
                {v.chat && (
                  <>
                    <dt>Damaged parts (told in the chat)</dt>
                    <dd>{v.chat.damaged_parts.length ? v.chat.damaged_parts.join(', ') : '-'}</dd>
                  </>
                )}
              </dl>
              {v.chat && <ChatTranscript chat={v.chat} />}
            </section>

            <section className="vc-card" aria-labelledby="photos-title">
              <div className="vc-heading-row">
                <h2 className="vc-subtitle" id="photos-title">
                  Photos
                </h2>
                {v.photo_model && (
                  <AiLabel
                    title="Photo damage detection"
                    text={`${v.photo_model}. Detections are indicators for the handler, not proof and not a decision.`}
                  />
                )}
              </div>
              {photos.length === 0 ? (
                <p className="vc-helper">No readable photo was sent.</p>
              ) : (
                <>
                  <p className="vc-helper" style={{ marginBottom: '1rem' }}>
                    Licence plates and timestamps are blurred.
                    {v.photo_model ? ' Boxes show the damage the detector found: indicators, not proof.' : ''}
                  </p>
                  <div className="vc-photos">
                    {photos.map((p) => (
                      <figure className="vc-photo" key={p.name}>
                        <img
                          src={p.url}
                          loading="lazy"
                          alt={
                            p.suffix === '.svg'
                              ? `Illustration ${p.name} (synthetic demo image)`
                              : `Photo ${p.name}, plate blurred, detected damage outlined`
                          }
                        />
                        <figcaption>{p.name}</figcaption>
                      </figure>
                    ))}
                  </div>
                </>
              )}
            </section>

            <section className="vc-card" aria-labelledby="quote-title">
              <h2 className="vc-subtitle" id="quote-title">
                Repair quote
              </h2>
              {docs.length === 0 && <p className="vc-helper">No repair quote was sent.</p>}
              {docs.map((d) => (
                <div key={d.name} style={{ marginBottom: '1rem' }}>
                  <div className="vc-spread" style={{ marginBottom: '0.5rem' }}>
                    <strong>{d.name}</strong>
                    {d.exists && (
                      <Link href={d.url} target="_blank" rel="noopener" renderIcon={Launch}>
                        Open the file
                      </Link>
                    )}
                  </div>
                  {d.text ? (
                    <pre className="vc-pre" aria-label={`Text of ${d.name}`}>
                      {d.text}
                    </pre>
                  ) : (
                    <p className="vc-helper">{d.issue ? sentence(d.issue) : 'The text of this file is not shown here.'}</p>
                  )}
                </div>
              ))}
            </section>

            {v.voice && v.voice.length > 0 && <VoiceCard voice={v.voice} attachments={v.attachments} />}

            <section className="vc-card" aria-labelledby="checks-title">
              <h2 className="vc-subtitle" id="checks-title">
                What the system checked
              </h2>
              <Checklist checks={v.checks} />
            </section>

            <section className="vc-card" aria-labelledby="decision-title">
              <h2 className="vc-subtitle" id="decision-title">
                System decision
              </h2>
              <div className="vc-row" style={{ marginBottom: '1rem' }}>
                <Tag type={v.decision.decision === 'covered' ? 'green' : v.decision.decision === 'not_covered' ? 'gray' : 'purple'}>
                  {v.decision.decision_label}
                </Tag>
                <span className="vc-helper">{v.decision.route_label}</span>
                {v.decision.eligible_amount_eur !== null && <span>Payable: {eur(v.decision.eligible_amount_eur)}</span>}
              </div>
              <p className="vc-helper" style={{ marginBottom: '0.75rem' }}>
                Decision made by explicit rules, not by AI.
              </p>
              <div className="vc-heading-row">
                <p style={{ maxWidth: '48rem' }}>{v.decision.explanation}</p>
                {v.decision.explanation_source === 'llm' && (
                  <AiLabel title="Explanation text" text="Qwen2.5 3B, validated by the citation checker. The decision itself comes from the rules." />
                )}
              </div>
              <p className="vc-helper" style={{ marginTop: '0.75rem' }}>
                {v.decision.explanation_source === 'llm'
                  ? 'Explanation rephrased by the local language model and checked against the cited evidence.'
                  : 'Explanation from the rule-based template (the optional language model was not used).'}
              </p>
              {v.decision.route === 'fraud_review' && (
                <p className="vc-helper" style={{ marginTop: '0.5rem' }}>
                  This claim is not rejected automatically. A person reviews it and decides.
                </p>
              )}
            </section>

            <Accordion align="start">
              <AccordionItem title="Technical details">
                <dl className="vc-dl" style={{ marginBottom: '1rem' }}>
                  <dt>Rule fired</dt>
                  <dd>
                    <code>{v.technical.rule_fired}</code>
                  </dd>
                  <dt>Citations</dt>
                  <dd>
                    <code>{v.technical.citations.join(', ') || '-'}</code>
                  </dd>
                  <dt>Error states</dt>
                  <dd>
                    <code>{v.technical.error_states.join(', ') || 'none'}</code>
                  </dd>
                  <dt>Confidence</dt>
                  <dd>
                    <span className="vc-inline-info">
                      {v.technical.confidence.toFixed(2)}
                      <InfoTip label="What does confidence mean?" text={CONFIDENCE_HELP} />
                    </span>
                  </dd>
                  <dt>Template text</dt>
                  <dd>{v.decision.template_explanation}</dd>
                </dl>
                <StructuredListWrapper isCondensed aria-label="Evidence used by the decision">
                  <StructuredListHead>
                    <StructuredListRow head>
                      <StructuredListCell head>Evidence</StructuredListCell>
                      <StructuredListCell head>Source</StructuredListCell>
                      <StructuredListCell head>Statement</StructuredListCell>
                    </StructuredListRow>
                  </StructuredListHead>
                  <StructuredListBody>
                    {v.evidences.map((e) => (
                      <StructuredListRow key={e.evidence_id}>
                        <StructuredListCell>
                          <code>{e.evidence_id}</code>
                        </StructuredListCell>
                        <StructuredListCell>{e.source}</StructuredListCell>
                        <StructuredListCell>{e.text}</StructuredListCell>
                      </StructuredListRow>
                    ))}
                  </StructuredListBody>
                </StructuredListWrapper>
                <Link href={href('audit', 'claim', claimRef)} renderIcon={Launch}>
                  Open this claim in the technical audit view
                </Link>
              </AccordionItem>
            </Accordion>
          </Column>

          <Column sm={4} md={8} lg={6}>
            <RiskCard risk={v.risk} />

            <section className="vc-card vc-card--accent" aria-labelledby="actions-title">
              <h2 className="vc-subtitle" id="actions-title">
                Your decision
              </h2>
              <p className="vc-helper" style={{ marginBottom: '1rem' }}>
                {v.decision.needs_human_decision
                  ? 'This claim is waiting for your decision. Every action needs a reason.'
                  : v.current.by === 'handler'
                    ? `Current decision: ${DECISION_TEXT[v.current.decision]} (by a handler). You can still act on it.`
                    : 'The system decided this claim automatically. You can still review it.'}
              </p>
              {saved && (
                <InlineNotification
                  kind="success"
                  lowContrast
                  title="Saved in the audit log"
                  subtitle={`${ACTION_TEXT[saved.action].verb}. The system output is unchanged.`}
                  onCloseButtonClick={() => setSaved(null)}
                />
              )}
              <div className="vc-demo-buttons">
                <Button kind="primary" onClick={() => setAction('approve')}>
                  Approve
                </Button>
                <Button kind="tertiary" renderIcon={Edit} onClick={() => setAction('override')}>
                  Override
                </Button>
                <Button kind="tertiary" renderIcon={DocumentAdd} onClick={() => setAction('request_documents')}>
                  Request documents
                </Button>
              </div>
            </section>

            <section className="vc-card" aria-labelledby="audit-title">
              <h2 className="vc-subtitle" id="audit-title">
                Audit log
              </h2>
              <AuditLog entries={v.audit_log} />
            </section>
          </Column>
        </Grid>
      )}

      {v && (
        <ActionModal
          action={action}
          view={v}
          onClose={() => setAction(null)}
          onDone={(entry) => {
            setAction(null);
            setSaved(entry);
            view.reload();
          }}
        />
      )}
    </>
  );
}
