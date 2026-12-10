import { Accordion, AccordionItem, Button, Column, Grid, Tag } from '@carbon/react';
import { CheckmarkFilled, CircleDash, InProgress, Add } from '@carbon/icons-react';
import { useEffect } from 'react';
import { DemoDataTag, ErrorBlock, LoadingBlock, PageHeading, ProcessedLocally } from '../components/common';
import { eur } from '../format';
import { useFetch, useFocusHeading } from '../hooks';
import { navigate } from '../router';
import type { ClientView } from '../types';
import { DEMO_CLAIMS } from './ClientHome';

const STATUS_TAG: Record<ClientView['status'], { text: string; type: 'green' | 'blue' | 'gray' | 'warm-gray' }> = {
  covered: { text: 'Covered', type: 'green' },
  not_covered: { text: 'Not covered', type: 'gray' },
  additional_check: { text: 'Being reviewed', type: 'blue' },
  documents_requested: { text: 'Documents needed', type: 'warm-gray' },
};

function StepIcon({ state }: { state: string }) {
  if (state === 'complete') return <CheckmarkFilled size={16} aria-hidden="true" style={{ fill: 'var(--vc-primary)' }} />;
  if (state === 'current') return <InProgress size={16} aria-hidden="true" />;
  return <CircleDash size={16} aria-hidden="true" />;
}

const STATE_WORDS: Record<string, string> = { complete: 'done', current: 'in progress', incomplete: 'not started' };

function ResultCard({ view }: { view: ClientView }) {
  const accent = view.status === 'covered' ? 'vc-card--accent' : view.status === 'not_covered' ? '' : 'vc-card--attention';
  return (
    <section className={`vc-card ${accent}`} aria-labelledby="result-title">
      <div className="vc-spread">
        <h2 className="vc-section-title" id="result-title" style={{ margin: 0 }}>
          {view.title}
        </h2>
        <Tag type={STATUS_TAG[view.status].type} size="md">
          {STATUS_TAG[view.status].text}
        </Tag>
      </div>
      {view.status === 'covered' && view.payable_amount_eur !== null && (
        <p className="vc-amount" aria-label={`Amount we pay: ${eur(view.payable_amount_eur)}`}>
          {eur(view.payable_amount_eur)}
        </p>
      )}
      <p style={{ marginTop: '1rem', maxWidth: '44rem' }}>{view.message}</p>
      {view.policy_clause && (
        <p className="vc-helper" style={{ marginTop: '0.75rem' }}>
          The part of your policy that applies: <strong>{view.policy_clause}</strong>
        </p>
      )}
      {view.reviewed_by_a_person && (
        <p className="vc-helper" style={{ marginTop: '0.75rem' }}>
          A member of our claims team reviewed this claim.
        </p>
      )}

      {view.documents_needed.length > 0 && (
        <>
          <h3 className="vc-subtitle" style={{ marginTop: '1.5rem' }}>
            Documents that would help
          </h3>
          <ul className="vc-list">
            {view.documents_needed.map((d) => (
              <li key={d}>{d}</li>
            ))}
          </ul>
        </>
      )}
      {view.next_steps.length > 0 && (
        <>
          <h3 className="vc-subtitle" style={{ marginTop: '1.5rem' }}>
            What happens next
          </h3>
          <ol className="vc-list" style={{ listStyle: 'decimal' }}>
            {view.next_steps.map((s) => (
              <li key={s}>{s}</li>
            ))}
          </ol>
        </>
      )}
    </section>
  );
}

export default function ClientClaim({ claimRef }: { claimRef: string | null }) {
  const view = useFetch<ClientView>(claimRef ? `/api/claims/${encodeURIComponent(claimRef)}/client-view` : null);
  const headingRef = useFocusHeading(claimRef);

  useEffect(() => {
    if (claimRef) {
      try {
        window.localStorage.setItem('vc.lastClaim', claimRef);
      } catch {
        /* ignore */
      }
    }
  }, [claimRef]);

  if (!claimRef) {
    return (
      <>
        <PageHeading headingRef={headingRef}>My claim</PageHeading>
        <p className="vc-lead">You have not sent a claim in this demo yet. File one, or open a demo claim.</p>
        <div className="vc-row">
          <Button renderIcon={Add} onClick={() => navigate('client')}>
            File a claim
          </Button>
          {DEMO_CLAIMS.map((d) => (
            <Button key={d.ref} kind="tertiary" onClick={() => navigate('client', 'claim', d.ref)}>
              {d.label}
            </Button>
          ))}
        </div>
      </>
    );
  }

  return (
    <Grid narrow>
      <Column sm={4} md={8} lg={11}>
        <div className="vc-spread">
          <PageHeading headingRef={headingRef}>My claim</PageHeading>
          <DemoDataTag />
        </div>
        <p className="vc-lead">
          Claim reference <strong>{claimRef}</strong>
          {view.data?.incident.date && (
            <>
              {' '}
              · {view.data.incident.kind} on {view.data.incident.date}
              {view.data.incident.declared_amount_eur !== null && <> · claimed {eur(view.data.incident.declared_amount_eur)}</>}
            </>
          )}
        </p>

        {view.loading && <LoadingBlock label="Loading your claim..." />}
        {view.error && <ErrorBlock message={view.error} title="We could not load this claim" />}

        {view.data && (
          <>
            <h2 className="vc-sr-only">Progress</h2>
            <ol className="vc-timeline" aria-label="Claim progress">
              {view.data.steps.map((s) => (
                <li key={s.label} data-state={s.state}>
                  <StepIcon state={s.state} />
                  <span>
                    {s.label}
                    <span className="vc-sr-only">: {STATE_WORDS[s.state] ?? s.state}</span>
                  </span>
                </li>
              ))}
            </ol>

            <ResultCard view={view.data} />

            <Accordion align="start">
              <AccordionItem title="Preview of your letter (draft)">
                <pre className="vc-letter" aria-label="Draft letter">
                  {view.data.letter}
                </pre>
              </AccordionItem>
            </Accordion>
            <ProcessedLocally text={view.data.notice} />
          </>
        )}
      </Column>
      <Column sm={4} md={8} lg={5}>
        <aside className="vc-card" aria-labelledby="other-demo">
          <h2 className="vc-subtitle" id="other-demo">
            Other demo claims
          </h2>
          <div className="vc-demo-buttons">
            {DEMO_CLAIMS.map((d) => (
              <Button
                key={d.ref}
                kind={d.ref === claimRef ? 'primary' : 'tertiary'}
                size="md"
                aria-current={d.ref === claimRef ? 'page' : undefined}
                onClick={() => navigate('client', 'claim', d.ref)}
              >
                {d.label} ({d.ref})
              </Button>
            ))}
            <Button kind="ghost" size="md" renderIcon={Add} onClick={() => navigate('client')}>
              File a new claim
            </Button>
          </div>
        </aside>
      </Column>
    </Grid>
  );
}
