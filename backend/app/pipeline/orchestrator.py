"""Orchestrateur déterministe du pipeline VeriClaim.

RÈGLE D'ARCHITECTURE (ARCHITECTURE.md) : « Le coordinateur est du code.
Il détermine les étapes, les retries et les états d'erreur. Un modèle de
langage ne doit pas décider dynamiquement quelles étapes de contrôle sont
nécessaires. » — ce module ne contient AUCUNE logique probabiliste.

Séquence :
  1. validation_agent       — formats, tailles, pièces requises
  2. form_agent             — déclaration → preuves sourcées
  3. document_agent         — PDF/txt/OCR → champs de devis
  4. image_agent            — SVG/photo → dommages observés
  5. contract_agent         — validité police + clauses citables (RAG)
  6. fraud_agent            — règles + ML → score 0-100 expliqué
  7. consistency_agent      — auditeur de cohérence inter-pièces
  8. check schema officiel  — rejet explicite si contrat violé
  9. arbitrate()            — décision finale (EvidenceStore uniquement)

Chaque spécialiste est isolé : sa panne est journalisée et devient un
état observable sans casser la chaîne (ARCHITECTURE.md, états d'erreur).
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from app.config import settings
from app.pipeline.agents import (
    arbiter,
    consistency_agent,
    contract_agent,
    document_agent,
    form_agent,
    fraud_agent,
    image_agent,
    validation_agent,
)
from app.pipeline.context import ClaimContext, DocumentInfo, PolicyInfo
from app.pipeline.errors import AgentFailure, ErrorState, PipelineError
from app.pipeline.evidence import build_store, check_against_official_schema
from app.schemas.decision import DecisionOutput
from app.schemas.evidence_store import EvidenceStore

POLICIES_PATH = settings.vehide_dir.parent / "synthetic-dataset" / "policies.json"

COVERAGE_ALIASES = {
    "dommages collision": "collision_damage",
    "collision": "collision_damage",
    "collision_damage": "collision_damage",
    "theft": "theft",
    "vol": "theft",
    "glass": "glass",
    "vitre": "glass",
    "responsabilité civile": "third_party_liability",
    "third_party_liability": "third_party_liability",
}


def load_policy(policy_id: str, form: dict[str, Any]) -> PolicyInfo:
    """Charge la police depuis policies.json, sinon depuis la déclaration."""
    policy = PolicyInfo()
    if POLICIES_PATH.exists():
        try:
            known = json.loads(POLICIES_PATH.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            known = []
        for p in known:
            if p.get("policy_id") == policy_id:
                policy = PolicyInfo(
                    policy_id=p["policy_id"],
                    product=p.get("product", ""),
                    effective_from=p.get("effective_from", ""),
                    effective_to=p.get("effective_to", ""),
                    coverage=[str(c) for c in p.get("coverage", [])],
                    deductible_eur=float(p.get("deductible_eur", 0)),
                    raw=p,
                    source="policies.json",
                )
                return policy

    form_policy = form.get("policy") or {}
    if form_policy:
        coverage_raw = form_policy.get("coverage", "")
        coverage_list = (
            [coverage_raw] if isinstance(coverage_raw, str) else list(coverage_raw)
        )
        policy = PolicyInfo(
            policy_id=policy_id or str(form_policy.get("policy_id", "")),
            product="from-form",
            effective_from=str(form_policy.get("effective_from", "") or ""),
            effective_to=str(form_policy.get("effective_to", "") or ""),
            coverage=[
                COVERAGE_ALIASES.get(str(c).lower(), str(c)) for c in coverage_list
            ],
            deductible_eur=float(form_policy.get("deductible_eur", 0) or 0),
            raw=form_policy,
            source="claim-form",
        )
    return policy


class Orchestrator:
    """Coordination du traitement d'un dossier de sinistre."""

    def __init__(self, audit_fn=None):
        self.audit_fn = audit_fn or (lambda **kw: None)

    # ------------------------------------------------------------------ run
    def process(
        self,
        claim_id: str,
        form: dict[str, Any],
        form_source: str,
        documents: list[DocumentInfo],
    ) -> tuple[DecisionOutput, EvidenceStore, ClaimContext]:
        """Exécute la chaîne complète ; retourne (décision, store, contexte)."""
        store = build_store(claim_id)
        ctx = ClaimContext(
            claim_id=claim_id,
            form=form,
            form_source=form_source,
            documents=documents,
            store=store,
            audit=self.audit_fn,
        )
        ctx.policy = load_policy(
            str(form.get("policy", {}).get("policy_id") or form.get("policy_id") or ""),
            form,
        )

        missing_roles = self._step(ctx, "validation",
                                   validation_agent.validate_documents)
        ctx.log("validation_result", missing_roles=missing_roles)
        # Spécialistes (ARCHITECTURE.md) : form / documents / images
        self._step(ctx, "form_analysis", form_agent.process_form)
        self._step(ctx, "document_extraction", document_agent.process_documents)
        self._step(ctx, "image_analysis", image_agent.process_images)
        # Agrégateur de fraude puis auditeur de cohérence
        self._step(ctx, "fraud_assessment", fraud_agent.process_fraud)
        self._step(ctx, "consistency_check", consistency_agent.check_consistency)
        # Raisonneur contrat : exploite les signaux de fraude et de cohérence
        # pour cibler les clauses C-03 / C-04 (RAG contextuel)
        self._step(ctx, "contract_analysis", contract_agent.process_contract)

        # Contrôle du contrat officiel : toute sortie invalide est rejetée.
        try:
            check_against_official_schema(store)
            ctx.log("evidence_store_schema_ok", level="info")
        except PipelineError as exc:
            ctx.log("evidence_store_schema_invalid", level="error",
                    message=exc.message)
            raise

        decision = arbiter.arbitrate(store)
        ctx.log(
            "decision_produced",
            decision=decision.decision,
            route=decision.route,
            fraud_score=decision.fraud_score,
            citations=decision.citations,
        )
        return decision, store, ctx

    # --------------------------------------------------------------- helper
    def _step(self, ctx: ClaimContext, name: str, fn, **kwargs) -> Any:
        """Exécute une étape en isolant sa panne (observable, non bloquante)."""
        started = time.perf_counter()
        try:
            result = fn(ctx, **kwargs) if kwargs else fn(ctx)
            ctx.log("step_completed", step=name, ms=round((time.perf_counter() - started) * 1000, 1))
            return result
        except PipelineError as exc:
            ctx.log("step_failed", level="error", step=name,
                    state=exc.state.value, message=exc.message)
            raise
        except Exception as exc:  # panne imprévue : isolée et journalisée
            ctx.log("step_unexpected_failure", level="error", step=name,
                    error=str(exc))
            raise AgentFailure(agent=name, message=str(exc)) from exc


def run_claim(
    claim_id: str,
    form: dict[str, Any],
    form_source: str,
    documents: list[DocumentInfo],
    audit_fn=None,
) -> dict[str, Any]:
    """Point d'entrée haut niveau : retourne un dict sérialisable complet."""
    orchestrator = Orchestrator(audit_fn=audit_fn)
    started = time.perf_counter()
    decision, store, ctx = orchestrator.process(claim_id, form, form_source, documents)
    total_ms = (time.perf_counter() - started) * 1000

    return {
        "decision": decision.model_dump(mode="json"),
        "evidence_store": store.to_dict(),
        "clause_matches": ctx.clause_matches,
        "damage_findings": ctx.damage_findings,
        "fraud_detail": ctx.fraud_result,
        "consistency": ctx.consistency_result,
        "timings": ctx.timings,
        "total_ms": round(total_ms, 1),
        "policy": {
            "policy_id": ctx.policy.policy_id,
            "product": ctx.policy.product,
            "effective_from": ctx.policy.effective_from,
            "effective_to": ctx.policy.effective_to,
            "coverage": ctx.policy.coverage,
            "deductible_eur": ctx.policy.deductible_eur,
            "source": ctx.policy.source,
        },
        "documents": [
            {
                "doc_id": d.doc_id,
                "filename": d.filename,
                "doc_type": d.doc_type,
                "status": d.status,
                "analysis": d.analysis,
                "ocr_chars": len(d.ocr_text or ""),
            }
            for d in ctx.documents
        ],
    }
