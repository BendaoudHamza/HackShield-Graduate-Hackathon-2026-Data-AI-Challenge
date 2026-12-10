// Technical audit: the control panel (claim, explanation writer, live result, degradations).
// Every expectation shown on a degradation tile comes from the API (eval/perturb.py, the same
// expectations the perturbation evaluation checks), never from text written here.
import { Button, ComboBox, ContentSwitcher, InlineLoading, Switch, Tag, Tile, Toggle, Tooltip } from '@carbon/react';
import { CheckmarkFilled, Reset, WarningAltFilled } from '@carbon/icons-react';
import { useEffect, useRef, useState } from 'react';
import { eur } from '../format';
import { navigate } from '../router';
import type { ClaimItem, DegradationExpectation, PipelineDecision, Route, RunResult } from '../types';

const ROUTE_WORD: Record<Route, string> = {
  automatic: 'automatic',
  human_review: 'human review',
  fraud_review: 'fraud review',
};
const DECISION_WORD: Record<string, string> = {
  covered: 'covered',
  not_covered: 'not covered',
  undetermined: 'undetermined',
};

/**
 * The decision's confidence, explained (staff spaces only, which are in English): it is the minimum over
 * the cited evidences (vericlaim/arbiter.py), not a calibrated probability.
 */
export const CONFIDENCE_HELP = 'Lowest confidence among the cited evidences (not a calibrated probability).';

type TagType ='green' | 'gray' | 'blue' | 'red' | 'cool-gray';

/** One status for the decision: red only for fraud review. */
export function statusTag(d: PipelineDecision): { text: string; type: TagType } {
  if (d.route === 'fraud_review') return { text: 'Fraud review', type: 'red' };
  if (d.route === 'human_review') return { text: 'Human review', type: 'blue' };
  if (d.decision === 'covered') return { text: 'Covered', type: 'green' };
  if (d.decision === 'not_covered') return { text: 'Not covered', type: 'gray' };
  return { text: DECISION_WORD[d.decision] ?? d.decision, type: 'cool-gray' };
}

const clausesOf = (d: PipelineDecision) => d.citations.filter((c) => /^C-\d{2}$/.test(c));

export function expectedText(e: DegradationExpectation): string {
  const what = e.routes?.length
    ? e.routes.map((r) => ROUTE_WORD[r]).join(' or ')
    : e.decision
      ? DECISION_WORD[e.decision]
      : 'a usable, explained result';
  return e.citation ? `${what} (${e.citation})` : what;
}

/** What was obtained, in the same short shape as the expectation (route or decision, then clauses). */
export function obtainedText(d: PipelineDecision, e: DegradationExpectation | null): string {
  const clauses = clausesOf(d);
  const shown = e?.citation && clauses.includes(e.citation) ? [e.citation] : clauses;
  const what = e?.decision && !e.routes?.length ? (DECISION_WORD[d.decision] ?? d.decision) : ROUTE_WORD[d.route];
  return shown.length ? `${what} (${shown.join(', ')})` : what;
}

/** The live result's values, shared by the card and the compact bar shown once the card scrolls away. */
function liveItems(d: PipelineDecision) {
  return [
    ['Route', ROUTE_WORD[d.route]],
    ['Eligible amount', d.eligible_amount_eur !== null ? eur(d.eligible_amount_eur) : '—'],
    ['Rule fired', d.rule_fired],
    ['Cited clauses', clausesOf(d).join(', ') || '—'],
    ['Fraud score', `${d.fraud_score.toFixed(2)} (risk ${String(d.fraud_risk ?? '-')})`],
  ] as const;
}

export function AuditControls({
  claimRef,
  claims,
  degrade,
  setDegrade,
  llm,
  setLlm,
  ollama,
  result,
  running,
}: {
  claimRef: string;
  claims: ClaimItem[] | null;
  degrade: Record<string, boolean>;
  setDegrade: (next: Record<string, boolean>) => void;
  llm: boolean;
  setLlm: (on: boolean) => void;
  ollama: boolean;
  result: RunResult | null;
  running: boolean;
}) {
  const d = result?.decision;
  const anyOn = Object.values(degrade).some(Boolean);
  const current = claims?.find((c) => c.claim_ref === claimRef) ?? null;
  const keys = Object.keys(result?.degradation_labels ?? {});

  // The live result stays in view: once its card scrolls under the header, a compact copy is pinned.
  const liveRef = useRef<HTMLElement>(null);
  const [pinned, setPinned] = useState(false);
  useEffect(() => {
    const el = liveRef.current;
    if (!el || typeof IntersectionObserver === 'undefined') return;
    // The header is 64 px, taller on phones (its partner-logo row): measure it.
    const header = Math.round(document.querySelector('.vc-header')?.getBoundingClientRect().height ?? 64);
    const io = new IntersectionObserver(([e]) => setPinned(!e.isIntersecting && e.boundingClientRect.top < 0), {
      rootMargin: `-${header}px 0px 0px 0px`,
    });
    io.observe(el);
    return () => io.disconnect();
  }, []);
  // While the bar is pinned, focused elements scroll into view below it, never under it.
  useEffect(() => {
    const root = document.documentElement;
    root.style.scrollPaddingTop = pinned ? 'calc(var(--vc-header-h) + 5rem)' : '';
    return () => {
      root.style.scrollPaddingTop = '';
    };
  }, [pinned]);

  useEffect(() => {
    if (llm && !ollama) setLlm(false);
  }, [llm, ollama, setLlm]);

  const writer = (
    <ContentSwitcher
      size="sm"
      selectedIndex={llm ? 1 : 0}
      onChange={({ index }) => setLlm(index === 1)}
      aria-labelledby="writer-label"
    >
      <Switch name="template" text="Template" />
      <Switch name="llm" text="LLM (local)" disabled={!ollama} />
    </ContentSwitcher>
  );

  return (
    <>
      <div className="vc-audit-top">
        <section className="vc-card vc-card--accent" aria-labelledby="claim-title">
          <h2 className="vc-subtitle" id="claim-title">
            Claim
          </h2>
          <ComboBox<ClaimItem>
            id="audit-claim"
            titleText="Claim number and incident"
            placeholder="Find a claim"
            items={claims ?? []}
            selectedItem={current}
            itemToString={(c) => c?.label ?? ''}
            shouldFilterItem={({ item, inputValue }) =>
              !inputValue || inputValue === current?.label || item.label.toLowerCase().includes(inputValue.toLowerCase())
            }
            onChange={({ selectedItem }) => {
              if (selectedItem && selectedItem.claim_ref !== claimRef) navigate('audit', 'claim', selectedItem.claim_ref);
            }}
            disabled={!claims}
          />
          <div className="vc-audit-writer">
            <span className="cds--label" id="writer-label">
              Explanation writer
            </span>
            {ollama ? (
              writer
            ) : (
              <Tooltip label="Needs a local Ollama server; none answers on this machine." align="bottom">
                <div className="vc-audit-writer__switch">{writer}</div>
              </Tooltip>
            )}
            {!ollama && <p className="vc-helper">LLM (local) needs Ollama running on this machine.</p>}
          </div>
        </section>

        <section
          className="vc-card vc-card--accent vc-live"
          aria-labelledby="live-title"
          aria-busy={running}
          ref={liveRef}
        >
          <div className="vc-live__head">
            <h2 className="vc-subtitle" id="live-title">
              Live result
            </h2>
            <span className="vc-live__running" style={{ visibility: running ? 'visible' : 'hidden' }}>
              <InlineLoading description={llm ? 'Running (language model: up to a minute)' : 'Running'} />
            </span>
          </div>
          <div aria-live="polite" aria-atomic="true">
            {d ? (
              <>
                <div className="vc-live__tags">
                  <Tag type={statusTag(d).type}>{statusTag(d).text}</Tag>
                  {anyOn && (
                    <Tag type="warm-gray" size="sm">
                      Degraded copy
                    </Tag>
                  )}
                </div>
                <dl className="vc-live__list">
                  {liveItems(d).map(([k, v]) => (
                    <div key={k}>
                      <dt>{k}</dt>
                      <dd>{k === 'Rule fired' || k === 'Cited clauses' ? <code>{v}</code> : v}</dd>
                    </div>
                  ))}
                </dl>
              </>
            ) : (
              <p className="vc-helper">Running the pipeline…</p>
            )}
          </div>
        </section>
      </div>

      <section className="vc-card" aria-labelledby="degrade-title">
        <div className="vc-spread">
          <h2 className="vc-subtitle" id="degrade-title" style={{ margin: 0 }}>
            Degrade this claim
          </h2>
          <Button kind="ghost" size="sm" renderIcon={Reset} onClick={() => setDegrade({})} disabled={!anyOn}>
            Reset
          </Button>
        </div>
        <p className="vc-helper vc-degrade__note">
          Runs on a temporary copy; data/ and results/ are never written. Each expectation is for that
          degradation alone: with several on, the first rule that applies decides.
          {result?.degradation_basis === 'pipeline' &&
            ' This claim has no label: the expectations start from its undegraded decision.'}
        </p>
        <ul className="vc-degrade-grid">
          {keys.map((k) => {
            const exp = result?.degradation_expectations[k] ?? null;
            const on = !!degrade[k];
            const check = on && !running && result?.options.includes(k) ? result.degradation_check[k] : undefined;
            return (
              <li key={k}>
                <Tile className={`vc-degrade-tile${on ? ' vc-degrade-tile--on' : ''}`}>
                  <div className="vc-degrade-tile__head">
                    <h3 className="vc-degrade-tile__title" id={`deg-title-${k}`}>
                      {result?.degradation_labels[k]}
                    </h3>
                    <Toggle
                      id={`deg-${k}`}
                      size="sm"
                      hideLabel
                      labelText=""
                      aria-labelledby={`deg-title-${k}`}
                      aria-describedby={`deg-help-${k}`}
                      toggled={on}
                      disabled={exp === null}
                      onToggle={(v: boolean) => setDegrade({ ...degrade, [k]: v })}
                    />
                  </div>
                  <p className="vc-degrade-tile__help" id={`deg-help-${k}`}>
                    {result?.degradation_help[k]}{' '}
                    <span className="vc-degrade-tile__expected">
                      {exp ? `Expected: ${expectedText(exp)}` : 'Does not apply to this claim.'}
                    </span>
                  </p>
                  {/* Exactly one line is reserved: the placeholder is replaced in place, nothing below moves. */}
                  <p
                    className={`vc-degrade-tile__result${check && d ? '' : ' vc-degrade-tile__result--empty'}`}
                    title={
                      check && d
                        ? `Obtained: ${obtainedText(d, exp)}${check.met ? '' : ` (differs: ${check.reasons.join('; ')})`}`
                        : undefined
                    }
                  >
                    {check && d ? (
                      <>
                        {check.met ? (
                          <CheckmarkFilled size={16} className="vc-icon-success" aria-hidden="true" />
                        ) : (
                          <WarningAltFilled size={16} className="vc-icon-warning" aria-hidden="true" />
                        )}
                        <span className="vc-degrade-tile__obtained">
                          Obtained: {obtainedText(d, exp)}
                          <span className="vc-sr-only">
                            {check.met ? ', as expected.' : `, differs from expected: ${check.reasons.join('; ')}.`}
                          </span>
                        </span>
                      </>
                    ) : (
                      <span className="vc-degrade-tile__obtained">
                        {on && running ? 'Running…' : exp ? 'Obtained: —' : ''}
                      </span>
                    )}
                  </p>
                </Tile>
              </li>
            );
          })}
        </ul>
      </section>

      {pinned && d && (
        <div className="vc-live-bar" aria-hidden="true">
          <strong>Live result</strong>
          <Tag type={statusTag(d).type} size="sm">
            {statusTag(d).text}
          </Tag>
          {anyOn && (
            <Tag type="warm-gray" size="sm">
              Degraded copy
            </Tag>
          )}
          {liveItems(d).map(([k, v], i) => (
            <span key={k} className={i >= 2 ? 'vc-live-bar__extra' : undefined}>
              <span className="vc-live-bar__key">{k}</span> {v}
            </span>
          ))}
          {running && <InlineLoading description="Running" />}
        </div>
      )}
    </>
  );
}
