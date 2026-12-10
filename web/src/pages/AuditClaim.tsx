import {
  Button,
  Column,
  CopyButton,
  DataTable,
  Grid,
  InlineLoading,
  InlineNotification,
  Link,
  Modal,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableHeader,
  TableRow,
  TableToolbar,
  TableToolbarContent,
  TableToolbarSearch,
  Tag,
} from '@carbon/react';
import {
  CheckmarkFilled,
  ChevronDown,
  ChevronUp,
  CircleDash,
  ErrorFilled,
  Launch,
  Play,
  WarningAltFilled,
} from '@carbon/icons-react';
import { Fragment, useCallback, useEffect, useId, useMemo, useState } from 'react';
import { api } from '../api';
import {
  AiLabel,
  DemoDataTag,
  ErrorBlock,
  InfoTip,
  LoadingBlock,
  PageHeading,
} from '../components/common';
import { Markdown } from '../components/Markdown';
import { useCapabilities } from '../components/voice';
import { eur } from '../format';
import { useEscape, useFetch, useFocusHeading } from '../hooks';
import { href } from '../router';
import type { Attachment, BlindProof, ClaimItem, Clause, Evidence, RunResult } from '../types';
import { AuditControls, CONFIDENCE_HELP, expectedText, obtainedText } from './AuditControls';
import { ROUTE_TAG } from './HandlerQueue';

const SOURCE_TEXT: Record<string, string> = { form: 'Form', pdf: 'Document', image: 'Image', contract: 'Contract' };
/** The demo claim with a voice statement, linked from the audio card of claims without one. */
const VOICE_DEMO = 'PHO-AUD-001';
const CITATION = /(ev-[\w-]+(?:#\d+)?|\bC-\d{2}\b)/g;
const AGENT_PREFIX: Record<string, string> = {
  form: 'ev-form-',
  document: 'ev-pdf-',
  image: 'ev-image-',
  policy: 'ev-policy-',
  audio: 'ev-audio-',
};
const AGENT_NAME: Record<string, string> = {
  form: 'Form',
  document: 'Document',
  image: 'Image',
  policy: 'Policy',
  audio: 'Audio',
};
/** A voice statement was attached but could not be transcribed (the audio agent records why on its
 * quality evidence: "low" = unreadable file, "unavailable" = no speech-to-text / rejected). */
const AUDIO_FAILED = new Set(['low', 'unavailable']);
function voiceFailed(evidences: Evidence[]): boolean {
  return evidences.some(
    (e) => e.evidence_id.startsWith('ev-audio-') && AUDIO_FAILED.has(String(e.attributes.audio_quality ?? '')),
  );
}
/** "no voice statement" is the normal case for most claims: said neutrally, never as a warning. */
const noVoice = (name: string, status: string) => name.endsWith('audio') && status === 'skipped';

const formatMs = (ms: number) => (ms >= 1000 ? `${(ms / 1000).toFixed(1)} s` : `${ms.toFixed(1)} ms`);

function Section({ n, title, children, id }: { n: number; title: string; children: React.ReactNode; id: string }) {
  return (
    <section className="vc-card" aria-labelledby={id}>
      <h2 className="vc-subtitle" id={id}>
        {n}. {title}
      </h2>
      {children}
    </section>
  );
}

function Status({ ok, yes, no }: { ok: boolean; yes: string; no: string }) {
  return (
    <span className="vc-row" style={{ gap: '0.5rem', display: 'inline-flex' }}>
      {ok ? (
        <CheckmarkFilled size={16} style={{ fill: 'var(--cds-support-success)' }} aria-hidden="true" />
      ) : (
        <ErrorFilled size={16} style={{ fill: 'var(--cds-support-error)' }} aria-hidden="true" />
      )}
      {ok ? yes : no}
    </span>
  );
}

/** An attachment's problem, said once: "missing", "unreadable", or the intake's own issue text. */
export function attachmentStatus(a: Attachment): string | null {
  if (!a.exists) return a.issue && a.issue !== 'missing' ? `missing (${a.issue})` : 'missing';
  if (a.issue) return a.issue;
  return a.readable ? null : 'unreadable';
}

type TraceStep = {
  name: string;
  status: string;
  duration_ms: number;
  detail: string;
  /** ms since the start of the run (trace.json); absent in traces written before the timeline */
  start_ms?: number | null;
  end_ms?: number | null;
};

const fmtMs = (ms: number) => (ms >= 100 ? ms.toFixed(0) : ms.toFixed(1));

/**
 * Gantt-style timeline of the run: x is time, one row per step. The five agents start together after
 * intake when they run in parallel, so their bars overlap.
 */
function TraceTimeline({ steps, parallel }: { steps: TraceStep[]; parallel: boolean }) {
  const timed = steps.filter((s) => s.start_ms != null && s.end_ms != null);
  if (timed.length < 2) return null;
  const total = Math.max(1, ...timed.map((s) => s.end_ms as number));
  const pct = (v: number) => `${Math.min(100, (v / total) * 100)}%`;
  return (
    <figure className="vc-gantt">
      <figcaption className="vc-helper">
        Timeline: one row per step, time from left to right ({fmtMs(total)} ms).
        {parallel ? ' The agents run at the same time, after intake.' : ' The agents ran one after the other.'}
      </figcaption>
      <ol className="vc-gantt__rows">
        {timed.map((s) => (
          <li key={s.name} className={`vc-gantt__row${s.name.startsWith('agent:') ? ' vc-gantt__row--agent' : ''}`}>
            <code className="vc-gantt__name">{s.name}</code>
            <span className="vc-gantt__track" aria-hidden="true">
              <span
                className="vc-gantt__bar"
                style={{ left: pct(s.start_ms as number), width: pct((s.end_ms as number) - (s.start_ms as number)) }}
              />
            </span>
            <span className="vc-sr-only">
              from {fmtMs(s.start_ms as number)} to {fmtMs(s.end_ms as number)} ms
            </span>
          </li>
        ))}
      </ol>
      <div className="vc-gantt__axis" aria-hidden="true">
        <span>0</span>
        <span>{fmtMs(total / 2)} ms</span>
        <span>{fmtMs(total)} ms</span>
      </div>
    </figure>
  );
}

const JSON_COLLAPSED_LINES = 12;

/**
 * Raw JSON at full card width: lines wrap (no inner scrollbar), the collapsed view shows ~12 lines with a
 * fade, and "Show more" sits below the code. The copy button is inside the block, top right.
 */
function JsonBlock({ value, label }: { value: unknown; label: string }) {
  const text = useMemo(() => JSON.stringify(value, null, 2), [value]);
  const lines = text.split('\n').length;
  const long = lines > JSON_COLLAPSED_LINES + 2;
  const [open, setOpen] = useState(false);
  const id = useId();
  return (
    <div className="vc-json">
      <div className={`vc-json__frame${long && !open ? ' vc-json__frame--collapsed' : ''}`}>
        <pre id={id} className="vc-json__code" aria-label={label}>
          <code>{text}</code>
        </pre>
        <div className="vc-json__copy">
          <CopyButton
            align="left"
            feedback="Copied"
            iconDescription="Copy the JSON"
            onClick={() => void navigator.clipboard?.writeText(text)}
          />
        </div>
      </div>
      {long && (
        <Button
          kind="ghost"
          size="sm"
          className="vc-json__more"
          renderIcon={open ? ChevronUp : ChevronDown}
          aria-expanded={open}
          aria-controls={id}
          onClick={() => setOpen((o) => !o)}
        >
          {open ? 'Show less' : `Show more (${lines} lines)`}
        </Button>
      )}
    </div>
  );
}

function clausesOf(r: RunResult): Record<string, Clause> {
  if (Array.isArray(r.clauses)) return Object.fromEntries(r.clauses.map((c) => [c.clause_id, c]));
  return Object.fromEntries(Object.entries(r.clauses).map(([id, c]) => [id, { ...c, clause_id: id }]));
}

function CitedText({
  text,
  onEvidence,
  onClause,
}: {
  text: string;
  onEvidence: (id: string) => void;
  onClause: (id: string) => void;
}) {
  const parts = text.split(CITATION);
  return (
    <p style={{ lineHeight: 1.8, maxWidth: '60rem' }}>
      {parts.map((p, i) =>
        i % 2 === 1 ? (
          <Link
            inline
            key={i}
            href="#"
            onClick={(e: React.MouseEvent) => {
              e.preventDefault();
              if (p.startsWith('ev-')) onEvidence(p);
              else onClause(p);
            }}
            aria-label={p.startsWith('ev-') ? `Evidence ${p}: highlight it in the table` : `Clause ${p}: open its text`}
          >
            <code>{p}</code>
          </Link>
        ) : (
          <Fragment key={i}>{p}</Fragment>
        ),
      )}
    </p>
  );
}

function EvidenceTable({ evidences, cited, highlight }: { evidences: Evidence[]; cited: Set<string>; highlight: string | null }) {
  const rows = evidences.map((e) => ({
    id: e.evidence_id,
    evidence_id: e.evidence_id,
    source: SOURCE_TEXT[e.source_type] ?? e.source_type,
    claim: e.claim,
    confidence: e.confidence,
    cited: cited.has(e.evidence_id) ? 'cited' : '',
  }));
  const headers = [
    { key: 'evidence_id', header: 'Evidence ID' },
    { key: 'source', header: 'Source' },
    { key: 'claim', header: 'Statement' },
    { key: 'confidence', header: 'Confidence' },
    { key: 'cited', header: 'Cited' },
  ];
  const refOf = new Map(evidences.map((e) => [e.evidence_id, e.source_ref]));
  return (
    <DataTable rows={rows} headers={headers} isSortable>
      {({ rows: tr, headers: th, getTableProps, getHeaderProps, getRowProps, getToolbarProps, onInputChange, getTableContainerProps }) => (
        <TableContainer {...getTableContainerProps()}>
          <TableToolbar {...getToolbarProps()} aria-label="Evidence table toolbar">
            <TableToolbarContent>
              <TableToolbarSearch
                persistent
                labelText="Search evidence"
                placeholder="Search evidence"
                onChange={(e) => onInputChange(e as React.ChangeEvent<HTMLInputElement>)}
              />
            </TableToolbarContent>
          </TableToolbar>
          <Table {...getTableProps()} size="sm" aria-label="EvidenceStore" className="vc-stack-table">
            <TableHead>
              <TableRow>
                {th.map((h) => {
                  const { key, ...props } = getHeaderProps({ header: h });
                  return (
                    <TableHeader key={key} {...props}>
                      {h.header}
                    </TableHeader>
                  );
                })}
              </TableRow>
            </TableHead>
            <TableBody>
              {tr.map((row) => {
                const { key, ...props } = getRowProps({ row });
                const v = Object.fromEntries(row.cells.map((c) => [c.info.header, c.value]));
                return (
                  <TableRow
                    key={key}
                    {...props}
                    id={`ev-row-${row.id}`}
                    className={highlight === row.id ? 'vc-highlight' : undefined}
                    tabIndex={highlight === row.id ? -1 : undefined}
                  >
                    <TableCell data-label="Evidence ID">
                      <div>
                        <code>{v.evidence_id}</code>
                        <div className="vc-helper">{refOf.get(row.id)}</div>
                      </div>
                    </TableCell>
                    <TableCell data-label="Source">{v.source}</TableCell>
                    <TableCell data-label="Statement">{v.claim}</TableCell>
                    <TableCell data-label="Confidence">{Number(v.confidence).toFixed(2)}</TableCell>
                    <TableCell data-label="Cited" className={v.cited ? undefined : 'vc-stack-table__empty'}>
                      {v.cited ? (
                        <Tag type="blue" size="sm">
                          Cited
                        </Tag>
                      ) : (
                        <span className="vc-sr-only">Not cited</span>
                      )}
                    </TableCell>
                  </TableRow>
                );
              })}
            </TableBody>
          </Table>
        </TableContainer>
      )}
    </DataTable>
  );
}

export default function AuditClaim({ claimRef }: { claimRef: string }) {
  const claims = useFetch<ClaimItem[]>('/api/claims');
  const [degrade, setDegrade] = useState<Record<string, boolean>>({});
  const [llm, setLlm] = useState(false);
  const caps = useCapabilities();
  const [result, setResult] = useState<RunResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [running, setRunning] = useState(false);
  const [highlight, setHighlight] = useState<string | null>(null);
  const [clause, setClause] = useState<Clause | null>(null);
  const [blind, setBlind] = useState<BlindProof | null>(null);
  const [blindBusy, setBlindBusy] = useState(false);
  const headingRef = useFocusHeading(claimRef);
  const closeClause = useCallback(() => setClause(null), []);
  useEscape(!!clause, closeClause);

  const activeKey = JSON.stringify({ claimRef, degrade, llm });
  useEffect(() => {
    let cancelled = false;
    setRunning(true);
    setError(null);
    setBlind(null);
    setHighlight(null);
    api
      .post<RunResult>('/api/run', { claim_ref: claimRef, degrade, llm })
      .then((r) => !cancelled && setResult(r))
      .catch((e: Error) => !cancelled && setError(e.message))
      .finally(() => !cancelled && setRunning(false));
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeKey]);

  const clauses = useMemo(() => (result ? clausesOf(result) : {}), [result]);
  const cited = useMemo(() => new Set(result?.decision.citations ?? []), [result]);

  const showEvidence = (id: string) => {
    const base = id.split('#')[0];
    setHighlight(base);
    window.setTimeout(() => {
      const row = document.getElementById(`ev-row-${base}`);
      row?.scrollIntoView({ behavior: 'smooth', block: 'center' });
      row?.focus({ preventScroll: true });
    }, 50);
  };
  const showClause = (id: string) => {
    const c = clauses[id];
    setClause(c ? { ...c, clause_id: id } : { clause_id: id, title: 'Unknown clause', text: 'This clause is not in the contract.' });
  };

  const runBlind = async () => {
    setBlindBusy(true);
    try {
      setBlind(await api.post<BlindProof>('/api/blind-proof', { claim_ref: claimRef, degrade }));
    } catch (e) {
      setBlind({ identical: false, error: (e as Error).message });
    } finally {
      setBlindBusy(false);
    }
  };

  const r = result;
  const d = r?.decision;
  const steps = (r?.trace.steps as TraceStep[] | undefined) ?? [];
  const traceAgents = (r?.trace.agents as { agent: string; status: string; detail: string; duration_ms: number }[] | undefined) ?? [];
  const validation = r?.trace.validation as
    | { regenerations: number; forced_review: boolean; reports: { valid: boolean; unknown_evidence: string[]; unknown_clauses: string[]; malformed: string[]; missing_required: string[] }[] }
    | undefined;
  const lastReport = validation?.reports[validation.reports.length - 1];
  const fraud = r?.store.fraud as { score: number; signals: unknown[] } | undefined;
  const consistency = r?.store.consistency as unknown as { status?: string; score?: number; issues: string[] } | undefined;
  const writer = r?.writer as { outcome?: string; reason?: string; reasons?: string[]; model?: string | null; attempts?: number; latency_ms?: number } | null;

  return (
    <>
      <div className="vc-spread">
        <PageHeading headingRef={headingRef}>Technical audit</PageHeading>
        <DemoDataTag />
      </div>
      <p className="vc-lead">
        The full pipeline for one claim, in the demo order: incoming claim, specialist outputs, EvidenceStore, consistency
        and fraud, decision with citations, validator, blind arbiter proof, writer, letter and trace.
      </p>

      <AuditControls
        claimRef={claimRef}
        claims={claims.data}
        degrade={degrade}
        setDegrade={setDegrade}
        llm={llm}
        setLlm={setLlm}
        ollama={!!caps.ollama}
        result={result}
        running={running}
      />

      {error && <ErrorBlock message={error} title="The pipeline run failed" />}
      {!r && running && <LoadingBlock label="Running the pipeline..." />}

      {r && d && (
        <div style={{ opacity: running ? 0.6 : 1 }}>
          <Section n={1} title="Incoming claim" id="s1">
            <dl className="vc-dl" style={{ marginBottom: '1rem' }}>
              <dt>Claim</dt>
              <dd>
                <code>{d.claim_id}</code> · {r.label.split(' · ').slice(1).join(' · ') || r.group}
              </dd>
              <dt>Source format</dt>
              <dd>{String(r.trace.source_format ?? '-')}</dd>
              <dt>Attachments</dt>
              <dd>
                {r.attachments.length === 0 && 'none'}
                {r.attachments.map((a) => (
                  <div key={a.name}>
                    <Link href={a.url} target="_blank" rel="noopener">
                      {a.name}
                    </Link>{' '}
                    <span className="vc-helper">
                      {a.kind}
                      {attachmentStatus(a) && ` · ${attachmentStatus(a)}`}
                    </span>
                  </div>
                ))}
              </dd>
              {r.options.length > 0 && (
                <>
                  <dt>Degradations applied</dt>
                  <dd>
                    <ul className="vc-list">
                      {r.options.map((k) => {
                        const check = r.degradation_check[k];
                        const exp = r.degradation_expectations[k];
                        return (
                          <li key={k}>
                            <strong>{r.degradation_labels[k] ?? k}</strong>: {r.degradation_notes[k]}
                            {check && exp && (
                              <span className="vc-helper">
                                {' '}
                                · expected {expectedText(exp)}, obtained {obtainedText(d, exp)}
                                {check.met ? ' (as expected)' : ` · differs: ${check.reasons.join('; ')}`}
                              </span>
                            )}
                          </li>
                        );
                      })}
                    </ul>
                  </dd>
                </>
              )}
            </dl>
            <h3 className="vc-helper" style={{ marginBottom: '0.5rem' }}>
              Raw claim record (JSON)
            </h3>
            <JsonBlock value={r.record} label="Raw claim record (JSON)" />
          </Section>

          <Section n={2} title="Specialist outputs" id="s2">
            <ul className="vc-agents" aria-label="Specialist agents">
              {r.agents.map((a) => {
                const t = traceAgents.find((x) => x.agent === a.agent);
                const n = r.store.evidences.filter((e) => e.evidence_id.startsWith(AGENT_PREFIX[a.agent] ?? '\0')).length;
                const skipped = !t || t.status === 'skipped';
                const ready = a.agent === 'audio' && skipped; // no recording in this claim: not a problem
                const failedVoice = a.agent === 'audio' && !skipped && voiceFailed(r.store.evidences);
                return (
                  <li className={`vc-kpi vc-agent${skipped && !ready ? ' vc-agent--skipped' : ''}`} key={a.agent}>
                    <div className="vc-agent__head">
                      <span className="vc-heading-row">
                        <h3 className="vc-agent__name">{AGENT_NAME[a.agent] ?? a.agent} agent</h3>
                        {a.agent === 'image' && /yolo/i.test(a.method) && (
                          <AiLabel title="Photo damage detection" text="YOLO11s trained on VehiDE photos. Detections are indicators, not proof; the decision comes from the rules." />
                        )}
                        {a.agent === 'audio' && !skipped && (
                          <AiLabel title="Voice transcription" text="faster-whisper speech-to-text, run locally. The transcript is an indicator; the decision comes from the rules." />
                        )}
                      </span>
                      {ready ? null : skipped ? (
                        <Tag size="sm" type="gray">
                          {t?.detail ? `Skipped — ${t.detail}` : 'Skipped'}
                        </Tag>
                      ) : failedVoice ? (
                        <Tag size="sm" type="warm-gray" renderIcon={WarningAltFilled}>
                          statement not usable
                        </Tag>
                      ) : (
                        <Tag size="sm" type={t.status === 'ok' ? 'green' : 'warm-gray'}>
                          {t.status}
                        </Tag>
                      )}
                    </div>
                    {ready && (
                      <div className="vc-agent__ready">
                        <p>
                          <CircleDash size={16} aria-hidden="true" /> Ready — no voice statement in this claim
                        </p>
                        {claimRef !== VOICE_DEMO && (
                          <Link href={href('audit', 'claim', VOICE_DEMO)}>See a claim with a voice statement ({VOICE_DEMO})</Link>
                        )}
                      </div>
                    )}
                    {!skipped && (
                      <dl className="vc-agent__facts">
                        <dt>Method</dt>
                        <dd>{a.method}</dd>
                        {t.detail && (
                          <>
                            <dt>Detail</dt>
                            <dd>{t.detail}</dd>
                          </>
                        )}
                        <dt>Output</dt>
                        <dd>
                          {n} evidence{n === 1 ? '' : 's'} · {formatMs(t.duration_ms)}
                        </dd>
                      </dl>
                    )}
                  </li>
                );
              })}
            </ul>
          </Section>

          <Section n={3} title="EvidenceStore" id="s3">
            <p className="vc-helper" style={{ marginBottom: '0.5rem' }}>
              {r.store.evidences.length} evidences · schema{' '}
              <Status ok={r.schema_valid} yes="valid" no={`invalid: ${r.schema_error ?? ''}`} /> · {cited.size} citations in the
              decision. Click a citation in section 5 to highlight its row.
            </p>
            <EvidenceTable evidences={r.store.evidences} cited={cited} highlight={highlight} />
          </Section>

          <Section n={4} title="Consistency and fraud score" id="s4">
            <Grid narrow>
              <Column sm={4} md={4} lg={8}>
                <h3 className="vc-helper">Consistency</h3>
                <p style={{ margin: '0.5rem 0' }}>
                  Status: <strong>{consistency?.status ?? (consistency?.issues.length ? 'issues found' : 'consistent')}</strong>
                </p>
                {consistency && consistency.issues.length > 0 ? (
                  <ul className="vc-list">
                    {consistency.issues.map((i) => (
                      <li key={i}>
                        <code style={{ whiteSpace: 'normal' }}>{i}</code>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="vc-helper">No contradiction between the sources.</p>
                )}
              </Column>
              <Column sm={4} md={4} lg={8}>
                <h3 className="vc-helper">Fraud score</h3>
                <p style={{ margin: '0.5rem 0' }}>
                  Score <strong>{(fraud?.score ?? d.fraud_score).toFixed(2)}</strong> · risk {String(d.fraud_risk ?? '-')} · thresholds:
                  medium ≥ {r.fraud_thresholds.medium}, high ≥ {r.fraud_thresholds.high}
                </p>
                <div
                  className="vc-risk-bar"
                  role="img"
                  aria-label={`Fraud score ${d.fraud_score.toFixed(2)}, thresholds ${r.fraud_thresholds.medium} and ${r.fraud_thresholds.high}`}
                >
                  <div className="vc-risk-bar__fill" style={{ width: `${Math.min(100, d.fraud_score * 100)}%` }} />
                  <div className="vc-risk-bar__mark" style={{ left: `${r.fraud_thresholds.medium * 100}%` }} />
                  <div className="vc-risk-bar__mark" style={{ left: `${r.fraud_thresholds.high * 100}%` }} />
                </div>
                {(d.fraud_signals as unknown[]).length === 0 ? (
                  <p className="vc-helper" style={{ marginTop: '1rem' }}>
                    No risk indicator.
                  </p>
                ) : (
                  <ul className="vc-list" style={{ marginTop: '1rem' }}>
                    {(d.fraud_signals as unknown[]).map((s, i) => (
                      <li key={i}>
                        <code style={{ whiteSpace: 'normal' }}>{typeof s === 'string' ? s : JSON.stringify(s)}</code>
                      </li>
                    ))}
                  </ul>
                )}
                <p className="vc-helper">Risk indicators, not proof of fraud. Fraud review means a person decides.</p>
              </Column>
            </Grid>
          </Section>

          <Section n={5} title="Decision" id="s5">
            <div className="vc-row" style={{ marginBottom: '1rem' }}>
              <Tag type={d.decision === 'covered' ? 'green' : d.decision === 'not_covered' ? 'gray' : 'purple'}>{d.decision}</Tag>
              <Tag type={ROUTE_TAG[d.route].type}>{ROUTE_TAG[d.route].text}</Tag>
              <span>
                Rule <code>{d.rule_fired}</code>
              </span>
              <span className="vc-inline-info">
                Confidence {d.confidence.toFixed(2)}
                <InfoTip label="What does confidence mean?" text={CONFIDENCE_HELP} />
              </span>
              {d.eligible_amount_eur !== null && <span>Eligible {eur(d.eligible_amount_eur)}</span>}
              {d.error_states.length > 0 && <span>Error states: {d.error_states.join(', ')}</span>}
            </div>
            <CitedText text={d.explanation} onEvidence={showEvidence} onClause={showClause} />
            <p className="vc-helper" style={{ marginTop: '0.75rem' }}>
              Citations:{' '}
              {d.citations.map((c, i) => (
                <Fragment key={c}>
                  {i > 0 && ', '}
                  <Link
                    href="#"
                    onClick={(e: React.MouseEvent) => {
                      e.preventDefault();
                      if (c.startsWith('ev-')) showEvidence(c);
                      else showClause(c);
                    }}
                  >
                    <code>{c}</code>
                  </Link>
                </Fragment>
              ))}
            </p>
          </Section>

          <Section n={6} title="Citation validator" id="s6">
            <dl className="vc-dl">
              <dt>Every cited ID exists</dt>
              <dd>
                <Status
                  ok={!!lastReport?.valid}
                  yes="yes"
                  no={`no (${[...(lastReport?.unknown_evidence ?? []), ...(lastReport?.unknown_clauses ?? []), ...(lastReport?.malformed ?? [])].join(', ')})`}
                />
              </dd>
              <dt>Required clauses cited</dt>
              <dd>
                <Status
                  ok={(lastReport?.missing_required ?? []).length === 0}
                  yes="yes"
                  no={`missing ${(lastReport?.missing_required ?? []).join(', ')}`}
                />
              </dd>
              <dt>Citations support the conclusion</dt>
              <dd>
                <Status
                  ok={r.citation_support.supported}
                  yes={`yes (rule ${r.citation_support.rule})`}
                  no={`no: unsupported ${r.citation_support.unsupported_citations.join(', ') || '-'}, missing ${r.citation_support.missing_required.join(', ') || '-'}`}
                />
              </dd>
              <dt>Regenerations</dt>
              <dd>
                {validation?.regenerations ?? 0}
                {validation?.forced_review ? ' · forced to human review' : ''}
              </dd>
              <dt>Output schema</dt>
              <dd>
                <Status ok={r.schema_valid} yes="valid" no={r.schema_error ?? 'invalid'} />
              </dd>
            </dl>
          </Section>

          <Section n={7} title="Blind arbiter proof" id="s7">
            <p style={{ maxWidth: '50rem', marginBottom: '1rem' }}>
              The arbiter is re-run in an empty folder that holds only <code>evidence-store.json</code>, with file access
              to the claim, its attachments and data/ blocked. The decision must be identical.
            </p>
            <div className="vc-row">
              <Button kind="primary" renderIcon={Play} onClick={runBlind} disabled={blindBusy || running}>
                Run the blind arbiter proof
              </Button>
              {blindBusy && <InlineLoading description="Running..." />}
            </div>
            {blind && (
              <div style={{ marginTop: '1rem' }} aria-live="polite">
                <InlineNotification
                  kind={blind.identical ? 'success' : 'error'}
                  lowContrast
                  hideCloseButton
                  title={blind.identical ? 'Identical decision' : 'Decisions differ'}
                  subtitle={
                    blind.identical
                      ? 'The arbiter decided from the EvidenceStore and the clauses alone.'
                      : String(blind.error ?? JSON.stringify(blind.diff))
                  }
                />
                <dl className="vc-dl">
                  <dt>Folder contents</dt>
                  <dd>
                    <code>{((blind.folder_contents as string[]) ?? []).join(', ') || '-'}</code>
                  </dd>
                  <dt>Blocked file accesses</dt>
                  <dd>{((blind.file_access_attempts as string[]) ?? []).length}</dd>
                </dl>
              </div>
            )}
          </Section>

          <Section n={8} title="Explanation writer" id="s8">
            <Grid narrow>
              <Column sm={4} md={4} lg={8}>
                <h3 className="vc-helper">Rule-based template (always produced)</h3>
                <p style={{ marginTop: '0.5rem' }}>{d.explanation}</p>
              </Column>
              <Column sm={4} md={4} lg={8}>
                <div className="vc-heading-row">
                  <h3 className="vc-helper">Local language model{writer?.model ? ` (${writer.model})` : ''}</h3>
                  {r.explanation_natural && <AiLabel title="Explanation text" text="Qwen2.5 3B, validated by the citation checker." />}
                </div>
                {r.explanation_natural ? (
                  <p style={{ marginTop: '0.5rem' }}>{r.explanation_natural}</p>
                ) : (
                  <p className="vc-helper" style={{ marginTop: '0.5rem' }}>
                    Not used: {writer?.reason ?? writer?.outcome ?? 'disabled'}.
                  </p>
                )}
                {writer && writer.outcome !== 'disabled' && (
                  <p className="vc-helper">
                    Outcome {writer.outcome} · {writer.attempts ?? 0} attempt(s) · {((writer.latency_ms ?? 0) / 1000).toFixed(1)} s
                    {writer.reasons?.length ? ` · rejected for: ${writer.reasons.join('; ')}` : ''}
                  </p>
                )}
              </Column>
            </Grid>
            <p className="vc-helper" style={{ marginTop: '1rem' }}>
              The language model only rewrites the text. Its output passes the same citation validator; if it fails twice the
              template is kept. It never changes the decision.
            </p>
          </Section>

          <Section n={9} title="Draft letter and trace" id="s9">
            <Grid narrow>
              <Column sm={4} md={8} lg={8}>
                <div className="vc-heading-row" style={{ marginBottom: '0.5rem' }}>
                  <h3 className="vc-helper">Draft letter</h3>
                  {r.letter_natural && <AiLabel title="Letter text" text="Qwen2.5 3B, validated by the citation checker." />}
                </div>
                {r.letter_natural || r.letter ? (
                  <Markdown source={(r.letter_natural ?? r.letter) as string} headingLevel={4} label="Draft letter" />
                ) : (
                  <p className="vc-helper">No letter written.</p>
                )}
              </Column>
              <Column sm={4} md={8} lg={8}>
                <h3 className="vc-helper" style={{ marginBottom: '0.5rem' }}>
                  Trace ({Number(r.trace.total_duration_ms ?? 0).toFixed(0)} ms in total)
                </h3>
                <TraceTimeline steps={steps} parallel={!!r.trace.agents_parallel} />
                <ol className="vc-checklist" aria-label="Pipeline trace, in order">
                  {steps.map((s) => (
                    <li key={s.name}>
                      {noVoice(s.name, s.status) ? (
                        <CircleDash size={16} style={{ fill: 'var(--cds-icon-secondary)' }} aria-hidden="true" />
                      ) : s.status === 'ok' && !(s.name === 'agent:audio' && voiceFailed(r.store.evidences)) ? (
                        <CheckmarkFilled size={16} style={{ fill: 'var(--cds-support-success)' }} aria-hidden="true" />
                      ) : (
                        <ErrorFilled size={16} style={{ fill: 'var(--cds-support-warning)' }} aria-hidden="true" />
                      )}
                      <div>
                        <div className="vc-spread">
                          <code>{s.name}</code>
                          <span className="vc-helper">
                            {s.duration_ms.toFixed(1)} ms
                            {s.status !== 'ok' && !noVoice(s.name, s.status) ? ` · ${s.status}` : ''}
                          </span>
                        </div>
                        {s.detail && <div className="vc-helper">{s.detail}</div>}
                      </div>
                    </li>
                  ))}
                </ol>
              </Column>
            </Grid>
          </Section>

          <p className="vc-helper">
            See also <Link href={href('handler', 'claim', claimRef)}>this claim in the handler workspace</Link> and{' '}
            <Link href={href('client', 'claim', claimRef)}>the client view</Link>.{' '}
            <Link href={href('audit', 'evaluation')} renderIcon={Launch}>
              Evaluation results
            </Link>
          </p>
        </div>
      )}

      <Modal
        open={!!clause}
        passiveModal
        modalLabel={clause?.clause_id}
        modalHeading={clause?.title ?? ''}
        onRequestClose={() => setClause(null)}
        size="sm"
      >
        <p>{clause?.text}</p>
        <p className="vc-helper" style={{ marginTop: '1rem' }}>
          Source: data/synthetic-dataset/contracts/auto-policy-synthetic.md
        </p>
      </Modal>
    </>
  );
}
