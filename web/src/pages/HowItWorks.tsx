import {
  Column,
  Grid,
  Link,
  StructuredListBody,
  StructuredListCell,
  StructuredListHead,
  StructuredListRow,
  StructuredListWrapper,
  Tag,
} from '@carbon/react';
import { ArrowDown, Launch } from '@carbon/icons-react';
import { PageHeading } from '../components/common';
import { useFocusHeading } from '../hooks';
import { href } from '../router';

const REPO = 'https://github.com/Totito3GG/HackShield-Graduate-Hackathon-2026-Data-AI-Challenge/blob/BRANCH_ExitCode';

type Kind = 'deterministic' | 'probabilistic' | 'optional';
const STAGES: { name: string; what: string; kind: Kind; blind?: boolean }[] = [
  { name: 'Intake', what: 'Reads the claim (format A or B), checks paths and dates, records every problem as an error state.', kind: 'deterministic' },
  { name: 'Specialist agents', what: 'Form, document, image and policy agents each turn one source into evidences with an ID (ev-...).', kind: 'probabilistic' },
  { name: 'EvidenceStore', what: 'One JSON store, validated against a schema. Everything after this point reads only the store.', kind: 'deterministic' },
  { name: 'Consistency check', what: 'Compares sources: dates, amounts, quote against declared amount, photos against the description.', kind: 'deterministic' },
  { name: 'Fraud score', what: 'Weighted risk indicators with fixed thresholds (medium 0.25, high 0.50). Indicators, never proof.', kind: 'deterministic' },
  { name: 'Arbiter', what: 'Applies the policy rules in order and cites the evidences and clauses it used. Sees only the store and the clauses.', kind: 'deterministic', blind: true },
  { name: 'Citation validator', what: 'Every cited ID must exist, required clauses must be cited, citations must support the rule. Otherwise: regenerate, then human review.', kind: 'deterministic', blind: true },
  { name: 'Explanation writer', what: 'Optional local language model (Qwen 2.5, 3B, on CPU) that rewrites the text. Checked by the same validator; the template is kept if it fails.', kind: 'optional' },
  { name: 'Outputs', what: 'decision.json, evidence-store.json, draft letter and trace. A person handles every claim that is not automatic.', kind: 'deterministic' },
];

const KIND_TAG: Record<Kind, { text: string; type: 'blue' | 'purple' | 'cool-gray' }> = {
  deterministic: { text: 'Deterministic', type: 'blue' },
  probabilistic: { text: 'Uses a model', type: 'purple' },
  optional: { text: 'Optional model', type: 'cool-gray' },
};

export default function HowItWorks() {
  const headingRef = useFocusHeading(null);
  return (
    <>
      <PageHeading headingRef={headingRef}>How it works</PageHeading>
      <p className="vc-lead">
        VeriClaim checks a motor claim against the policy and explains its decision with citations. Models only read the
        documents; rules make the decision, and a person makes every decision the rules cannot make safely.
      </p>

      <Grid narrow>
        <Column sm={4} md={8} lg={9}>
          <section className="vc-card vc-card--accent" aria-labelledby="pipeline-title">
            <h2 className="vc-subtitle" id="pipeline-title">
              The pipeline, step by step
            </h2>
            <ol className="vc-pipeline" aria-label="Pipeline stages, in order">
              {STAGES.map((s, i) => (
                <li key={s.name} className={s.blind ? 'vc-pipeline__stage vc-pipeline__stage--blind' : 'vc-pipeline__stage'}>
                  <div className="vc-spread">
                    <strong>
                      {i + 1}. {s.name}
                    </strong>
                    <span className="vc-row">
                      {s.blind && (
                        <Tag size="sm" type="teal">
                          Blind zone
                        </Tag>
                      )}
                      <Tag size="sm" type={KIND_TAG[s.kind].type}>
                        {KIND_TAG[s.kind].text}
                      </Tag>
                    </span>
                  </div>
                  <p className="vc-helper" style={{ marginTop: '0.25rem' }}>
                    {s.what}
                  </p>
                  {i < STAGES.length - 1 && (
                    <ArrowDown size={16} className="vc-pipeline__arrow" aria-hidden="true" />
                  )}
                </li>
              ))}
            </ol>
          </section>
        </Column>

        <Column sm={4} md={8} lg={7}>
          <section className="vc-card" aria-labelledby="blind-title">
            <h2 className="vc-subtitle" id="blind-title">
              The blind-arbiter boundary
            </h2>
            <p>
              The arbiter and the validator never open the claim, its attachments or the data folder. They receive the
              EvidenceStore and the contract clauses, nothing else. So every fact in a decision has an evidence ID, and the
              audit view can prove it: the <Link inline href={href('audit', 'claim', 'PHO-001')}>blind arbiter proof</Link> re-runs
              the arbiter in an empty folder with file access blocked and compares the decisions.
            </p>
          </section>

          <section className="vc-card" aria-labelledby="det-title">
            <h2 className="vc-subtitle" id="det-title">
              Deterministic and probabilistic parts
            </h2>
            <StructuredListWrapper isCondensed aria-label="Deterministic and probabilistic parts">
              <StructuredListHead>
                <StructuredListRow head>
                  <StructuredListCell head>Part</StructuredListCell>
                  <StructuredListCell head>How it works</StructuredListCell>
                </StructuredListRow>
              </StructuredListHead>
              <StructuredListBody>
                {[
                  ['Image agent', 'YOLO11s detector trained on VehiDE (7 damage classes). Probabilistic: confidence is stored with each evidence.'],
                  ['Document agent', 'Rule-based extraction of amounts and dates from PDF or text quotes.'],
                  ['Decision and routing', 'Fixed rules over the EvidenceStore: same input, same decision, every time.'],
                  ['Fraud score', 'Fixed weights and thresholds. A high score routes to a person, never to a rejection.'],
                  ['Writer (optional)', 'Local Qwen 2.5 3B on CPU, behind the citation validator. It can change wording, never the decision.'],
                ].map(([a, b]) => (
                  <StructuredListRow key={a}>
                    <StructuredListCell noWrap>{a}</StructuredListCell>
                    <StructuredListCell>{b}</StructuredListCell>
                  </StructuredListRow>
                ))}
              </StructuredListBody>
            </StructuredListWrapper>
          </section>

          <section className="vc-card" aria-labelledby="ethics-title">
            <h2 className="vc-subtitle" id="ethics-title">
              Rules this app follows
            </h2>
            <ul className="vc-list">
              <li>The client view never shows a fraud score, a risk indicator or suspicion wording. A fraud review reads “Additional check by our team”.</li>
              <li>Handlers see risk indicators with the note “Risk indicators, not proof of fraud”. Nothing is rejected automatically on fraud.</li>
              <li>Every handler action needs a reason and is stored in an audit log. It never changes the pipeline output.</li>
              <li>Files are processed locally. Photos are always shown with the licence plate stamp blurred. Demo data only.</li>
            </ul>
          </section>

          <section className="vc-card" aria-labelledby="docs-title">
            <h2 className="vc-subtitle" id="docs-title">
              Read more
            </h2>
            <ul className="vc-list">
              <li>
                <Link href={`${REPO}/docs/TEAM_README.md`} target="_blank" rel="noopener noreferrer" renderIcon={Launch}>
                  README: overview and how to run
                </Link>
              </li>
              <li>
                <Link href={`${REPO}/docs/DEFENCE.md`} target="_blank" rel="noopener noreferrer" renderIcon={Launch}>
                  DEFENCE: the five jury questions, with proof
                </Link>
              </li>
              <li>
                <Link href={`${REPO}/docs/ETHICS.md`} target="_blank" rel="noopener noreferrer" renderIcon={Launch}>
                  ETHICS: fairness, privacy and human oversight
                </Link>
              </li>
            </ul>
            <p className="vc-helper">These links open GitHub. The app itself makes no request outside this computer.</p>
          </section>
        </Column>
      </Grid>
    </>
  );
}
