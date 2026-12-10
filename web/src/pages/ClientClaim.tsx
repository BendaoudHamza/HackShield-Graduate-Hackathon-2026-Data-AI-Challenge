import { Accordion, AccordionItem, Button, Column, Grid, Tag } from '@carbon/react';
import { Add, CheckmarkFilled, CircleDash, InProgress } from '@carbon/icons-react';
import { useEffect } from 'react';
import { ChatLauncher, requestAssistant } from '../components/ChatBubble';
import { AiLabel, DemoDataTag, ErrorBlock, LoadingBlock, PageHeading, ProcessedLocally } from '../components/common';
import { Markdown } from '../components/Markdown';
import { useFetch, useFocusHeading } from '../hooks';
import { CLIENT_TEXTS, eurLang, type ClientTexts, type Lang } from '../i18n';
import { navigate } from '../router';
import type { ClientView } from '../types';
import { DemoClaimsPanel } from './ClientHome';

const STATUS_TAG: Record<ClientView['status'], 'green' | 'blue' | 'gray' | 'warm-gray'> = {
  covered: 'green',
  not_covered: 'gray',
  additional_check: 'blue',
  documents_requested: 'warm-gray',
};

function StepIcon({ state }: { state: string }) {
  if (state === 'complete') return <CheckmarkFilled size={16} aria-hidden="true" style={{ fill: 'var(--vc-primary)' }} />;
  if (state === 'current') return <InProgress size={16} aria-hidden="true" />;
  return <CircleDash size={16} aria-hidden="true" />;
}

function ResultCard({ view, t, lang }: { view: ClientView; t: ClientTexts; lang: Lang }) {
  const accent = view.status === 'covered' ? 'vc-card--accent' : view.status === 'not_covered' ? '' : 'vc-card--attention';
  return (
    <section className={`vc-card ${accent}`} aria-labelledby="result-title">
      <div className="vc-spread">
        <h2 className="vc-section-title" id="result-title" style={{ margin: 0 }}>
          {view.title}
        </h2>
        <Tag type={STATUS_TAG[view.status]} size="md">
          {t.status[view.status]}
        </Tag>
      </div>
      {view.status === 'covered' && view.payable_amount_eur !== null && (
        <p className="vc-amount">
          <span className="vc-sr-only">{t.amountWePay}: </span>
          {eurLang(view.payable_amount_eur, lang)}
        </p>
      )}
      <p style={{ marginTop: '1rem', maxWidth: '44rem' }}>{view.message}</p>
      {view.photo_findings && (
        <div className="vc-heading-row" style={{ marginTop: '0.75rem' }}>
          <p>{view.photo_findings}</p>
          <AiLabel lang={lang} text={t.aiPhoto} />
        </div>
      )}
      {view.policy_clauses.length > 0 && (
        <div style={{ marginTop: '1rem' }}>
          <h3 className="vc-helper" id="clauses-title">
            {view.policy_clauses.length > 1 ? t.clausesApply : t.clauseApplies}
          </h3>
          <ul className="vc-clauses" aria-labelledby="clauses-title">
            {view.policy_clauses.map((c) => (
              <li key={c}>{c}</li>
            ))}
          </ul>
        </div>
      )}
      {view.reviewed_by_a_person && (
        <p className="vc-helper" style={{ marginTop: '0.75rem' }}>
          {t.reviewedByPerson}
        </p>
      )}
      {view.documents_needed.length > 0 && (
        <>
          <h3 className="vc-subtitle" style={{ marginTop: '1.5rem' }}>
            {t.documentsHelp}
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
            {t.nextSteps}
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

export default function ClientClaim({ claimRef, lang }: { claimRef: string | null; lang: Lang }) {
  const t = CLIENT_TEXTS[lang];
  const view = useFetch<ClientView>(
    claimRef ? `/api/claims/${encodeURIComponent(claimRef)}/client-view?lang=${lang}` : null,
  );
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

  // The launcher here starts a new declaration with the assistant on the "Déclarer" page.
  const launcher = (
    <ChatLauncher
      lang={lang}
      onOpen={() => {
        requestAssistant();
        navigate('client');
      }}
    />
  );

  if (!claimRef) {
    return (
      <div className="vc-client-page">
        <PageHeading headingRef={headingRef}>{t.myClaim}</PageHeading>
        <p className="vc-lead">{t.noClaim}</p>
        <div className="vc-row">
          <Button renderIcon={Add} onClick={() => navigate('client')}>
            {t.fileClaim}
          </Button>
        </div>
        <div style={{ marginTop: '1.5rem', maxWidth: '28rem' }}>
          <DemoClaimsPanel lang={lang} title={t.loadDemo} help={t.loadDemoHelp} />
        </div>
        {launcher}
      </div>
    );
  }

  const v = view.data;
  return (
    <Grid narrow className="vc-client-page">
      <Column sm={4} md={8} lg={11}>
        <div className="vc-spread">
          <PageHeading headingRef={headingRef}>{t.myClaim}</PageHeading>
          <DemoDataTag text={t.demoData} />
        </div>
        <p className="vc-lead">
          {t.reference} <strong>{claimRef}</strong>
          {v?.incident.date && (
            <>
              {' '}
              · {t.on(v.incident.kind, v.incident.date)}
              {v.incident.declared_amount_eur !== null && <> · {t.claimed(eurLang(v.incident.declared_amount_eur, lang))}</>}
            </>
          )}
          {(v?.policy_name || v?.policy_description) && (
            <>
              <br />
              {t.yourPolicy} {[v.policy_name, v.policy_description].filter(Boolean).join(' · ')}
            </>
          )}
        </p>

        {view.loading && !v && <LoadingBlock label={t.loadingClaim} />}
        {view.error && <ErrorBlock message={view.error} title={t.loadError} />}

        {v && (
          <>
            <ol className="vc-timeline" aria-label={t.progress}>
              {v.steps.map((s) => (
                <li key={s.label} data-state={s.state}>
                  <StepIcon state={s.state} />
                  <span>
                    {s.label}
                    <span className="vc-sr-only">: {t.states[s.state] ?? s.state}</span>
                  </span>
                </li>
              ))}
            </ol>

            <ResultCard view={v} t={t} lang={lang} />

            <Accordion align="start" key={claimRef}>
              <AccordionItem title={t.letterPreview}>
                {v.letter_source === 'ai' && (
                  <div className="vc-heading-row" style={{ marginBottom: '0.5rem' }}>
                    <p className="vc-helper">{t.aiLetterShort}</p>
                    <AiLabel lang={lang} text={t.aiLetter} />
                  </div>
                )}
                <Markdown source={v.letter} label={t.letter} headingLevel={3} />
              </AccordionItem>
            </Accordion>
            <ProcessedLocally text={v.notice} />
          </>
        )}
      </Column>
      <Column sm={4} md={8} lg={5}>
        <DemoClaimsPanel lang={lang} title={t.otherDemo} current={claimRef}>
          <Button kind="ghost" size="md" renderIcon={Add} onClick={() => navigate('client')} style={{ marginTop: '0.5rem' }}>
            {t.newClaim}
          </Button>
        </DemoClaimsPanel>
      </Column>
      {launcher}
    </Grid>
  );
}
