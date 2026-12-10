import {
  Button,
  CodeSnippet,
  Column,
  DataTable,
  Grid,
  InlineLoading,
  InlineNotification,
  Link,
  Modal,
  Select,
  SelectItem,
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
  Toggle,
} from '@carbon/react';
import { CheckmarkFilled, ErrorFilled, Launch, Play } from '@carbon/icons-react';
import { Fragment, useCallback, useEffect, useMemo, useState } from 'react';
import { api } from '../api';
import { AiLabel, DemoDataTag, ErrorBlock, LoadingBlock, PageHeading } from '../components/common';
import { eur } from '../format';
import { useEscape, useFetch, useFocusHeading } from '../hooks';
import { href, navigate } from '../router';
import type { BlindProof, ClaimItem, Clause, Evidence, RunResult } from '../types';
import { ROUTE_TAG } from './HandlerQueue';

const DEGRADATIONS: { key: string; label: string; expected: string }[] = [
  { key: 'drop_attachment', label: 'Drop an attachment', expected: 'Missing evidence: the claim goes to human review, never to fraud review.' },
  { key: 'shift_date', label: 'Move the incident date out of the policy period', expected: 'Rule R3: not covered, citing the policy period.' },
  { key: 'corrupt_estimate', label: 'Corrupt the repair estimate', expected: 'Unreadable document: recorded error state, human review.' },
  { key: 'inflate_amount', label: 'Inflate the declared amount x3', expected: 'Amount gap risk indicator: higher fraud score, a person reviews.' },
];

const SOURCE_TEXT: Record<string, string> = { form: 'Form', pdf: 'Document', image: 'Image', contract: 'Contract' };
const CITATION = /(ev-[\w-]+(?:#\d+)?|\bC-\d{2}\b)/g;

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
          <Table {...getTableProps()} size="sm" aria-label="EvidenceStore">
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
                    <TableCell>
                      <code>{v.evidence_id}</code>
                      <div className="vc-helper">{refOf.get(row.id)}</div>
                    </TableCell>
                    <TableCell>{v.source}</TableCell>
                    <TableCell>{v.claim}</TableCell>
                    <TableCell>{Number(v.confidence).toFixed(2)}</TableCell>
                    <TableCell>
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
  const steps = (r?.trace.steps as { name: string; status: string; duration_ms: number; detail: string }[] | undefined) ?? [];
  const traceAgents = (r?.trace.agents as { agent: string; status: string; detail: string; duration_ms: number }[] | undefined) ?? [];
  const validation = r?.trace.validation as
    | { regenerations: number; forced_review: boolean; reports: { valid: boolean; unknown_evidence: string[]; unknown_clauses: string[]; malformed: string[]; missing_required: string[] }[] }
    | undefined;
  const lastReport = validation?.reports[validation.reports.length - 1];
  const fraud = r?.store.fraud as { score: number; signals: unknown[] } | undefined;
  const consistency = r?.store.consistency as unknown as { status?: string; score?: number; issues: string[] } | undefined;
  const maxStep = Math.max(1, ...steps.map((s) => s.duration_ms));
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

      <section className="vc-card vc-card--accent" aria-labelledby="controls-title">
        <h2 className="vc-subtitle" id="controls-title">
          Claim and degraded cases
        </h2>
        <Grid narrow>
          <Column sm={4} md={4} lg={6}>
            <Select
              id="audit-claim"
              labelText="Claim"
              value={claimRef}
              onChange={(e) => navigate('audit', 'claim', e.target.value)}
              disabled={claims.loading}
            >
              {(claims.data ?? [{ claim_ref: claimRef, label: claimRef, title: { fr: claimRef, en: claimRef }, group: '' } as ClaimItem]).map((c) => (
                <SelectItem key={c.claim_ref} value={c.claim_ref} text={c.label} />
              ))}
            </Select>
            <div style={{ marginTop: '1rem' }}>
              <Toggle
                id="toggle-llm"
                labelText="Explanation writer"
                labelA="Template only"
                labelB="Local language model (slow, needs Ollama)"
                toggled={llm}
                onToggle={(on: boolean) => setLlm(on)}
              />
            </div>
          </Column>
          <Column sm={4} md={4} lg={10}>
            <fieldset>
              <legend className="cds--label">Degrade this claim (runs on a temporary copy; data/ and results/ are never written)</legend>
              {DEGRADATIONS.map((g) => (
                <div key={g.key} style={{ marginBottom: '0.5rem' }}>
                  <Toggle
                    id={`deg-${g.key}`}
                    size="sm"
                    labelText={g.label}
                    hideLabel={false}
                    labelA="Off"
                    labelB="On"
                    toggled={!!degrade[g.key]}
                    onToggle={(on: boolean) => setDegrade((x) => ({ ...x, [g.key]: on }))}
                  />
                  {degrade[g.key] && <p className="vc-helper">Expected: {g.expected}</p>}
                </div>
              ))}
            </fieldset>
          </Column>
        </Grid>
        <div aria-live="polite" style={{ minHeight: '2rem', marginTop: '0.5rem' }}>
          {running && <InlineLoading description={llm ? 'Running the pipeline and the language model (can take a minute)...' : 'Running the pipeline...'} />}
        </div>
      </section>

      {error && <ErrorBlock message={error} title="The pipeline run failed" />}
      {!r && running && <LoadingBlock label="Running the pipeline..." />}

      {r && d && (
        <div style={{ opacity: running ? 0.6 : 1 }}>
          {r.degradations.length > 0 && (
            <InlineNotification
              kind="warning"
              lowContrast
              hideCloseButton
              title="Degraded run"
              subtitle={`Applied: ${r.degradations.join('; ')}. The original claim files are unchanged.`}
            />
          )}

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
                      {!a.exists ? ' · missing' : !a.readable ? ' · unreadable' : ''}
                      {a.issue ? ` · ${a.issue}` : ''}
                    </span>
                  </div>
                ))}
              </dd>
            </dl>
            <CodeSnippet type="multi" feedback="Copied" maxCollapsedNumberOfRows={8} aria-label="Raw claim record (JSON)">
              {JSON.stringify(r.record, null, 2)}
            </CodeSnippet>
          </Section>

          <Section n={2} title="Specialist outputs" id="s2">
            <div className="vc-kpis" style={{ marginBottom: 0 }}>
              {r.agents.map((a) => {
                const t = traceAgents.find((x) => x.agent === a.agent);
                const prefix = { form: 'ev-form-', document: 'ev-pdf-', image: 'ev-image-', policy: 'ev-policy-' }[a.agent] ?? '';
                const n = r.store.evidences.filter((e) => e.evidence_id.startsWith(prefix)).length;
                return (
                  <div className="vc-kpi" key={a.agent}>
                    <div className="vc-spread">
                      <span className="vc-heading-row">
                        <strong style={{ textTransform: 'capitalize' }}>{a.agent} agent</strong>
                        {a.agent === 'image' && /yolo/i.test(a.method) && (
                          <AiLabel title="Photo damage detection" text="YOLO11s trained on VehiDE photos. Detections are indicators, not proof; the decision comes from the rules." />
                        )}
                      </span>
                      <Tag size="sm" type={t?.status === 'ok' ? 'green' : 'warm-gray'}>
                        {t?.status ?? '-'}
                      </Tag>
                    </div>
                    <div className="vc-helper" style={{ marginTop: '0.5rem' }}>
                      Method: {a.method}
                    </div>
                    <div className="vc-helper">{t?.detail}</div>
                    <div className="vc-helper">
                      {n} evidence{n === 1 ? '' : 's'} · {t ? `${t.duration_ms.toFixed(1)} ms` : '-'}
                    </div>
                  </div>
                );
              })}
            </div>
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
              <span>Confidence {d.confidence.toFixed(2)}</span>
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
                <pre className="vc-letter">{r.letter_natural ?? r.letter ?? 'No letter written.'}</pre>
              </Column>
              <Column sm={4} md={8} lg={8}>
                <h3 className="vc-helper" style={{ marginBottom: '0.5rem' }}>
                  Trace ({Number(r.trace.total_duration_ms ?? 0).toFixed(0)} ms in total)
                </h3>
                <ol className="vc-checklist" aria-label="Pipeline trace, in order">
                  {steps.map((s) => (
                    <li key={s.name}>
                      {s.status === 'ok' ? (
                        <CheckmarkFilled size={16} style={{ fill: 'var(--cds-support-success)' }} aria-hidden="true" />
                      ) : (
                        <ErrorFilled size={16} style={{ fill: 'var(--cds-support-warning)' }} aria-hidden="true" />
                      )}
                      <div>
                        <div className="vc-spread">
                          <code>{s.name}</code>
                          <span className="vc-helper">
                            {s.duration_ms.toFixed(1)} ms{s.status !== 'ok' ? ` · ${s.status}` : ''}
                          </span>
                        </div>
                        <div
                          aria-hidden="true"
                          style={{
                            height: 4,
                            marginTop: 4,
                            width: `${Math.max(1, (s.duration_ms / maxStep) * 100)}%`,
                            background: 'var(--cds-border-interactive)',
                          }}
                        />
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
