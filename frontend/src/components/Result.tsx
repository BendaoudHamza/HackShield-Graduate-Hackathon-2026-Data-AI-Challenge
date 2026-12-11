import { ArrowRight, BookOpen, ChevronDown, CircleCheck, ClipboardCheck, FileSearch, ShieldAlert, ShieldX } from "lucide-react";
import type { Decision } from "../api/claims";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible";

const money = new Intl.NumberFormat("en-IE", { style: "currency", currency: "EUR" });
const outcomes = { COVERED: "Covered", NOT_COVERED: "Not covered", HUMAN_REVIEW: "Needs review" };
const icons = { COVERED: CircleCheck, NOT_COVERED: ShieldX, HUMAN_REVIEW: ShieldAlert };

export function ResultPlaceholder() {
  return <Card className="workspace-card">
    <CardHeader className="panel-head">
      <div className="section-icon"><ClipboardCheck size={19} aria-hidden="true" /></div>
      <div>
        <CardTitle>Coverage decision</CardTitle>
        <CardDescription>Outcome and supporting evidence</CardDescription>
      </div>
    </CardHeader>
    <CardContent className="panel-content">
      <div className="empty-result">
        <div className="empty-icon"><FileSearch size={29} strokeWidth={1.55} aria-hidden="true" /></div>
        <h2>Awaiting your claim</h2>
        <p>Enter a claim or load a sample, then select <strong>Check coverage</strong>.</p>
      </div>
    </CardContent>
  </Card>;
}

export function Result({ result, previous }: { result: Decision; previous: Decision | null }) {
  const byId = new Map(result.evidence_store.evidences.map(item => [item.evidence_id, item]));
  const risk = result.fraud_risk_score;
  const OutcomeIcon = icons[result.decision];
  return <Card className="workspace-card result-card" aria-labelledby="decision">
    <CardHeader className="panel-head">
      <div className="section-icon"><ClipboardCheck size={19} aria-hidden="true" /></div>
      <div>
        <CardTitle>Coverage decision</CardTitle>
        <CardDescription>{result.claim_id}</CardDescription>
      </div>
    </CardHeader>
    <CardContent className="panel-content grid gap-4">
      <div className="outcome" data-decision={result.decision}>
        <OutcomeIcon size={21} aria-hidden="true" />
        <h2 id="decision">{outcomes[result.decision]}</h2>
      </div>
      {previous && <div className="comparison">
        <span>Previous check</span><strong>{outcomes[previous.decision]}</strong><ArrowRight size={15} aria-hidden="true" />
        <strong>{outcomes[result.decision]}</strong>
      </div>}
      <p className="text-sm leading-relaxed">{result.explanation}</p>
      <dl className="result-metrics">
        {result.eligible_amount_eur !== null && <div>
          <dt>Eligible amount</dt>
          <dd>{money.format(result.eligible_amount_eur)}</dd>
          <p>After deductible</p>
        </div>}
        <div><dt>Fraud risk</dt><dd>{risk === null ? "Unknown" : `${Math.round(risk * 100)}/100`}</dd></div>
      </dl>
      {result.decision === "HUMAN_REVIEW" && <p className="text-sm text-muted-foreground">A claims reviewer should verify the evidence below.</p>}
      <Collapsible className="review-details">
        <CollapsibleTrigger asChild>
          <Button variant="ghost" type="button" className="review-trigger">
            <BookOpen /> Review details <ChevronDown className="review-chevron ml-auto" />
          </Button>
        </CollapsibleTrigger>
        <CollapsibleContent className="review-content">
          <p>Route <Badge variant="secondary">{result.route.replaceAll("_", " ")}</Badge></p>
          <h3>Policy clauses</h3>
          <ul>{result.matched_clauses.map(clause => <li key={clause.clause_id}>
            <strong>{clause.clause_id}</strong> {byId.get(clause.evidence_id)?.claim}
          </li>)}</ul>
          {result.generated_explanation && <p>{result.generated_explanation.text}</p>}
          {result.issues.length > 0 && <><h3>Issues</h3><ul>{result.issues.map(issue => <li key={issue.code}>
            {issue.description}<small>{issue.code}</small>
          </li>)}</ul></>}
          <h3>Evidence</h3>
          <ul>{result.evidence_store.evidences.map(item => <li key={item.evidence_id}>
            {item.claim}
            <small>{item.source_ref} · {item.evidence_id}{result.citations.includes(item.evidence_id) && " · Cited"}</small>
          </li>)}</ul>
          {result.fraud_signals.length > 0 && <><h3>Fraud signals</h3><ul>{result.fraud_signals.map(signal =>
            <li key={signal.code}>{signal.description}<small>{signal.evidence_ids.join(", ")}</small></li>)}</ul></>}
        </CollapsibleContent>
      </Collapsible>
    </CardContent>
  </Card>;
}
