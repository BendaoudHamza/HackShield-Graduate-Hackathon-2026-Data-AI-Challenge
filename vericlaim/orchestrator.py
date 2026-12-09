"""Orchestrateur deterministe (ARCHITECTURE.md : "Le coordinateur est du code").

Ordre fixe des etapes, retries bornes, etats d'erreur explicites, trace horodatee.
Un agent en echec n'arrete pas la chaine : son erreur est enregistree et la
decision bascule vers une revue humaine si des preuves manquent.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Callable

from . import arbiter, consistency, fraud, letter, validator
from .agents import document_agent, form_agent, image_agent, policy_agent
from .contract import ContractRetriever
from .intake import IntakeError, load_claim_file, load_policies
from .models import (Claim, ClaimResult, Consistency, Decision, ErrorState, EvidenceStore, FraudAssessment,
                     PipelineIssue, StepTrace)

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_POLICIES = ROOT / "data" / "synthetic-dataset" / "policies.json"
DEFAULT_CONTRACT = ROOT / "data" / "synthetic-dataset" / "contracts" / "auto-policy-synthetic.md"
MAX_RETRIES = 1


class Pipeline:
    def __init__(self, policies_path: str | Path | None = DEFAULT_POLICIES,
                 contract_path: str | Path = DEFAULT_CONTRACT):
        self.policies = load_policies(policies_path) if policies_path and Path(policies_path).exists() else {}
        self.retriever = ContractRetriever.from_file(contract_path)

    # ------------------------------------------------------------------ helpers
    def _step(self, trace: list[StepTrace], name: str, fn: Callable, issues: list[PipelineIssue]):
        """Execute une etape avec retry borne ; retourne (resultat | None)."""
        last_exc = None
        for attempt in range(MAX_RETRIES + 1):
            t0 = time.perf_counter()
            try:
                out = fn()
                trace.append(StepTrace(step=name, status="ok" if attempt == 0 else "retried",
                                       duration_ms=round((time.perf_counter() - t0) * 1000, 2)))
                return out
            except Exception as exc:  # noqa: BLE001 - toute erreur d'agent est capturee et tracee
                last_exc = exc
        trace.append(StepTrace(step=name, status="failed", duration_ms=0.0, detail=repr(last_exc)))
        issues.append(PipelineIssue(state=ErrorState.EXTRACTION_FAILED, step=name,
                                    message=f"Echec de l'etape apres {MAX_RETRIES + 1} tentative(s) : {last_exc!r}"))
        return None

    # ------------------------------------------------------------------ main
    def run_file(self, claim_path: str | Path, claim_id: str | None = None) -> ClaimResult:
        t_start = time.perf_counter()
        trace: list[StepTrace] = []
        t0 = time.perf_counter()
        try:
            claim, issues = load_claim_file(claim_path, self.policies, claim_id)
        except IntakeError as err:
            trace.append(StepTrace(step="intake", status="failed",
                                   duration_ms=round((time.perf_counter() - t0) * 1000, 2), detail=str(err)))
            return self._rejected(claim_id or Path(claim_path).stem, err.issues, trace, t_start)
        trace.append(StepTrace(step="intake", status="ok", duration_ms=round((time.perf_counter() - t0) * 1000, 2),
                               detail=f"{len(claim.attachments)} piece(s), {len(issues)} probleme(s)"))
        return self.run_claim(claim, issues, trace, t_start)

    def run_claim(self, claim: Claim, issues: list[PipelineIssue], trace: list[StepTrace] | None = None,
                  t_start: float | None = None) -> ClaimResult:
        trace = trace if trace is not None else []
        t_start = t_start or time.perf_counter()
        evidences = []

        # agents specialistes (chacun ne voit que sa modalite)
        for name, fn in (
            ("form_agent", lambda: form_agent.run(claim)),
            ("policy_agent", lambda: policy_agent.run(claim)),
            ("image_agent", lambda: image_agent.run(claim.attachments)),
            ("document_agent", lambda: document_agent.run(claim.attachments)),
        ):
            out = self._step(trace, name, fn, issues)
            if out:
                evs, agent_issues = out
                evidences += evs
                issues += agent_issues

        # cohérence -> fraude -> EvidenceStore
        cons, findings = self._step(trace, "consistency_audit", lambda: consistency.audit(evidences), issues) or (
            Consistency(status="ambiguous", issues=["audit de coherence indisponible"]), [])
        provisional = EvidenceStore(claim_id=claim.claim_id, evidences=evidences,
                                    fraud=FraudAssessment(score=0, signals=[]), consistency=cons)
        complete = not arbiter.evidence_gaps(provisional)
        fraud_res = self._step(trace, "fraud_aggregator", lambda: fraud.assess(evidences, findings, complete), issues)
        if fraud_res is None:
            fraud_res = FraudAssessment(score=0.5, signals=["Agregateur indisponible : revue requise."],
                                        risk_level="unknown", assessable=False)
        store = EvidenceStore(claim_id=claim.claim_id, evidences=evidences, fraud=fraud_res, consistency=cons)

        schema_errs = validator.schema_errors(store)
        trace.append(StepTrace(step="schema_validation", status="ok" if not schema_errs else "failed",
                               duration_ms=0.0, detail="; ".join(schema_errs)))
        if schema_errs:
            issues.append(PipelineIssue(state=ErrorState.EXTRACTION_FAILED, step="schema_validation",
                                        message="EvidenceStore invalide : " + "; ".join(schema_errs)))

        # RAG contractuel
        clauses = self._step(trace, "contract_retrieval", self.retriever.retrieve_all, issues) or {}

        # arbitre aveugle : EvidenceStore + clauses + metadonnees d'erreur, rien d'autre
        decision = self._step(trace, "arbiter", lambda: arbiter.decide(store, clauses, issues), issues)
        if decision is None:
            decision = self._fallback(claim.claim_id, store, issues, "Arbitre indisponible.")

        t0 = time.perf_counter()
        decision = validator.enforce(decision, store, self.retriever.ids())
        trace.append(StepTrace(step="citation_validation", status="ok" if decision.status != "citation_invalid"
                               else "failed", duration_ms=round((time.perf_counter() - t0) * 1000, 2)))

        # statut observable : une erreur en cours de route ne doit jamais s'afficher "ok"
        if decision.status == "ok" and any(i.state in (ErrorState.LOW_QUALITY, ErrorState.EXTRACTION_FAILED,
                                                       ErrorState.INVALID_INPUT) for i in decision.errors):
            decision = decision.model_copy(update={"status": "degraded"})
        decision = decision.model_copy(update={"letter": letter.draft(decision)})
        return ClaimResult(decision=decision, evidence_store=store,
                           retrieved_clauses=list(clauses.values()), trace=trace,
                           total_ms=round((time.perf_counter() - t_start) * 1000, 2))

    # ------------------------------------------------------------------ fallbacks
    def _fallback(self, claim_id: str, store: EvidenceStore | None, issues: list[PipelineIssue],
                  why: str) -> Decision:
        return Decision(
            claim_id=claim_id, decision="undetermined", route="human_review",
            fraud_score=store.fraud.score if store else 0.0,
            fraud_risk=store.fraud.risk_level if store else "unknown",
            fraud_signals=store.fraud.signals if store else [], eligible_amount_eur=None, citations=[],
            confidence=0.0, needs_human_review=True, explanation=why + " Revue humaine requise.",
            status="degraded", errors=issues + [PipelineIssue(state=ErrorState.NEEDS_HUMAN_REVIEW,
                                                              step="orchestrator", message=why)],
        )

    def _rejected(self, claim_id: str, issues: list[PipelineIssue], trace: list[StepTrace],
                  t_start: float) -> ClaimResult:
        d = self._fallback(claim_id, None, issues, "Dossier rejete a la reception (invalid_input).")
        d = d.model_copy(update={"status": "invalid_input"})
        d = d.model_copy(update={"letter": letter.draft(d)})
        return ClaimResult(decision=d, evidence_store=None, trace=trace,
                           total_ms=round((time.perf_counter() - t_start) * 1000, 2))
