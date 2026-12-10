"""Deterministic orchestrator (owner: AI). Code, not an LLM, decides the steps.

validate -> extract (form, images, estimate) -> consistency -> fraud -> blind arbiter
-> citation validation -> Decision. Every failure becomes an explicit status; the run always ends.
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Callable

from pydantic import ValidationError

from . import consistency, fraud
from .matrix import build_matrix
from .retrieval import retrieve
from .arbiter import decide, exclusion_clause
from .contract import ClauseIndex
from .extractors.estimate import ExtractionError, extract_estimate, slugify
from .extractors.form import extract_form
from .extractors.image import RASTER, extract_image
from .schemas import ClaimInput, Decision, Evidence, EvidenceStore, FraudResult, Policy
from .validators import invalid_citations, unsupported_conclusion

IMAGE_EXT = {".svg"} | RASTER
DOC_EXT = {".txt", ".pdf"}

Arbiter = Callable[[EvidenceStore, ClauseIndex], Decision]


def _error_decision(claim_id: str, status: str, msg: str) -> Decision:
    return Decision(claim_id=claim_id, status=status, decision="undetermined", route="human_review",
                    needs_human_review=True, confidence=0.0, errors=[msg],
                    explanation=f"Traitement interrompu proprement ({status}) : {msg}")


def build_store(claim: ClaimInput, policy: Policy, base_dir: Path, vision=None, registry=None) -> EvidenceStore:
    store = EvidenceStore(claim_id=claim.claim_id)
    store.extend(extract_form(claim, policy))
    has_estimate = False
    for rel in claim.attachments:
        path = (base_dir / rel).resolve()
        suffix, slug = path.suffix.lower(), slugify(path.stem)
        kind = "image" if suffix in IMAGE_EXT else "doc" if suffix in DOC_EXT else None
        if kind is None:
            store.add(Evidence(evidence_id=f"ev-unsupported-{slug}", source_type="form", source_ref=rel,
                               claim=f"Type de fichier non supporte : {path.name}.", confidence=0.0,
                               attributes={"error": "invalid_input"}))
            continue
        if kind == "doc":
            has_estimate = True  # a document slot was provided (even if unreadable)
        if not path.exists():
            store.add(Evidence(evidence_id=f"ev-missing-file-{slug}", source_type="form", source_ref=rel,
                               claim=f"Fichier reference mais introuvable : {path.name}.", confidence=0.0,
                               attributes={"missing": True, "error": "invalid_input"}))
            continue
        try:
            store.extend(extract_image(path, vision=vision, registry=registry, claim_id=claim.claim_id)
                         if kind == "image" else extract_estimate(path))
        except Exception as exc:  # any extractor failure is isolated: the run always ends
            store.add(Evidence(evidence_id=f"ev-extraction-failed-{slug}", source_type="pdf" if kind == "doc" else "image",
                               source_ref=rel, claim=f"Extraction en echec pour {path.name} : {exc}",
                               confidence=0.0, attributes={"error": "extraction_failed"}))
    if not has_estimate:
        store.add(Evidence(evidence_id="ev-missing-estimate", source_type="form", source_ref="attachments",
                           claim="Aucun devis de reparation n'est joint au dossier.", confidence=1.0,
                           attributes={"missing": True}))
    return store


def process_claim(raw_claim: dict, policies: dict[str, Policy], clauses: ClauseIndex, base_dir: Path,
                  arbiter: Arbiter = decide, vision=None, registry=None) -> tuple[Decision, EvidenceStore | None]:
    t0 = time.perf_counter()
    cid = str(raw_claim.get("claim_id", "UNKNOWN"))
    try:
        claim = ClaimInput.model_validate(raw_claim)
    except ValidationError as exc:
        d = _error_decision(cid, "invalid_input", "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()))
        d.latency_ms = round((time.perf_counter() - t0) * 1000, 2)
        return d, None
    policy = policies.get(claim.policy_id)
    if policy is None:
        d = _error_decision(cid, "invalid_input", f"Police inconnue : {claim.policy_id}")
        d.latency_ms = round((time.perf_counter() - t0) * 1000, 2)
        return d, None

    store = build_store(claim, policy, base_dir, vision, registry)
    store.consistency = consistency.audit(store)
    if exclusion_clause(store):  # no payout at stake -> fraud scoring not applicable
        store.fraud = FraudResult(score=0.0, level="low", signals=[
            "[N/A] Scoring de fraude non applicable : garantie exclue (C-02), aucun paiement en jeu."])
    else:
        store.fraud = fraud.score_fraud(store)

    store.clauses = retrieve(store, clauses)  # RAG: only these clauses may be cited
    store.matrix = build_matrix(store)

    decision = arbiter(store, clauses)  # blind: store + clauses only
    bad = invalid_citations(decision, store, clauses)
    unsupported = None if bad else unsupported_conclusion(decision, clauses)
    if bad or unsupported:
        msg = f"Citations inexistantes ou non retrouvees rejetees : {bad}" if bad else unsupported
        decision = _error_decision(cid, "citation_invalid", msg)
        decision.fraud_score, decision.fraud_level = store.fraud.score, store.fraud.level
    elif decision.route != "automatic":
        decision.status = "needs_human_review"
    if decision.status == "needs_human_review":
        codes = {str(e.attributes["error"]) for e in store.evidences if e.attributes.get("error")}
        decision.errors.extend(sorted(codes))
        for state in ("extraction_failed", "low_quality", "invalid_input"):  # most specific state wins
            if state in codes:
                decision.status = state
                break
    decision.latency_ms = round((time.perf_counter() - t0) * 1000, 2)
    return decision, store


def load_inputs(dataset_dir: Path):
    dataset_dir = Path(dataset_dir)
    claims = json.loads((dataset_dir / "claims.json").read_text(encoding="utf-8"))
    policies = {p["policy_id"]: Policy.model_validate(p)
                for p in json.loads((dataset_dir / "policies.json").read_text(encoding="utf-8"))}
    clauses = ClauseIndex.from_markdown(dataset_dir / "contracts" / "auto-policy-synthetic.md")
    return claims, policies, clauses
