import type { Decision } from "../api/claims";

const money = new Intl.NumberFormat("en-IE", { style: "currency", currency: "EUR" });
export const outcomes = { COVERED: "Covered", NOT_COVERED: "Not covered", HUMAN_REVIEW: "Needs review" };

export function Result({ result, previous }: { result: Decision; previous: Decision | null }) {
  const byId = new Map(result.evidence_store.evidences.map(item => [item.evidence_id, item]));
  const risk = result.fraud_risk_score;
  return <section className="card result" data-decision={result.decision} aria-labelledby="decision">
    <p className="muted">{result.claim_id}</p>
    <h2 id="decision">{outcomes[result.decision]}</h2>
    {previous && <p className="comparison">Previous check for this claim: <strong>{outcomes[previous.decision]}</strong>.</p>}
    <p>{result.explanation}</p>
    {result.eligible_amount_eur !== null && <p><strong>{money.format(result.eligible_amount_eur)}</strong> eligible after deductible</p>}
    <p>Fraud risk <strong>{risk === null ? "Unknown" : `${Math.round(risk * 100)}/100`}</strong></p>
    <p className="muted">{result.decision === "HUMAN_REVIEW" ?
      "Next step: have a claims reviewer verify the evidence below." :
      "Next step: review the cited policy and source evidence before relying on this demo decision."}</p>
    <details>
      <summary>Review details</summary>
      <p>Route <strong>{result.route.replaceAll("_", " ")}</strong></p>
      <h3>Policy clauses</h3>
      <ul>{result.matched_clauses.map(clause => <li key={clause.clause_id}>
        <strong>{clause.clause_id}</strong> {byId.get(clause.evidence_id)?.claim}
      </li>)}</ul>
      {result.generated_explanation && <p>{result.generated_explanation.text}</p>}
      <h3>Evidence</h3>
      <ul>{result.evidence_store.evidences.map(item => <li key={item.evidence_id}>
        {item.claim} <small>{item.source_ref} · {item.evidence_id}{result.citations.includes(item.evidence_id) && " · Cited"}</small>
      </li>)}</ul>
      {result.issues.length > 0 && <><h3>Issues</h3><ul>{result.issues.map(issue => <li key={issue.code}>{issue.description} <small>{issue.code}</small></li>)}</ul></>}
      {result.fraud_signals.length > 0 && <><h3>Fraud signals</h3><ul>{result.fraud_signals.map(signal =>
        <li key={signal.code}>{signal.description}<small>{signal.evidence_ids.join(", ")}</small></li>)}</ul></>}
    </details>
  </section>;
}
