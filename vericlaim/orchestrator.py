"""Orchestrateur deterministe (regle N6 : le coordinateur est du code).

Graphe fixe, aucune etape choisie par un modele :

    intake
      -> [form | image x N | document x N]        (en parallele, ThreadPoolExecutor)
      -> EvidenceStore (preuves)
      -> [contrat RAG | agregateur fraude]         (en parallele)
      -> auditeur de coherence
      -> EvidenceStore valide (schema JSON de l'organisateur)
      -> arbitre aveugle (recoit une COPIE JSON du store, rien d'autre)
      -> validateur de citations (rejet + regeneration)
      -> lettre

Chaque panne d'agent devient un ErrorState ; le graphe va toujours jusqu'au bout et
la latence de chaque etape est mesuree.
"""
from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable

from vericlaim.agents import arbiter as arbiter_mod
from vericlaim.agents.consistency_agent import audit
from vericlaim.agents.contract_agent import clause_ids, retrieve_clauses
from vericlaim.agents.document_agent import analyze_document
from vericlaim.agents.form_agent import analyze_form
from vericlaim.agents.fraud_agent import score_fraud
from vericlaim.agents.image_agent import analyze_image
from vericlaim.agents.intake import validate_claim
from vericlaim.agents.letter_writer import write_letter
from vericlaim.schemas import Decision, ErrorState, Evidence, EvidenceStore
from vericlaim.validators.citations import decide_with_validation
from vericlaim.validators.schema import validate_evidence_store_json

MAX_WORKERS = 8


@dataclass
class StepTrace:
    name: str
    status: str
    latency_ms: float
    issues: list[str] = field(default_factory=list)


@dataclass
class ClaimResult:
    claim_id: str
    intake_status: str
    store: EvidenceStore
    decision: Decision
    letter: str
    steps: list[StepTrace]
    citation_journal: list[dict]
    contract_trace: dict
    total_latency_ms: float

    def to_dict(self) -> dict:
        return {
            "claim_id": self.claim_id,
            "intake_status": self.intake_status,
            "decision": self.decision.model_dump(mode="json"),
            "evidence_store": self.store.model_dump(mode="json"),
            "letter": self.letter,
            "steps": [asdict(s) for s in self.steps],
            "citation_journal": self.citation_journal,
            "contract_trace": self.contract_trace,
            "total_latency_ms": round(self.total_latency_ms, 1),
        }


def _timed(name: str, fn: Callable, *args, **kwargs):
    """Execute une etape ; une exception ne casse jamais le graphe."""
    t0 = time.perf_counter()
    try:
        out = fn(*args, **kwargs)
        err = None
    except Exception as e:  # noqa: BLE001 - toute panne devient un etat d'erreur trace
        out, err = None, f"{type(e).__name__}: {e}"
    return out, err, (time.perf_counter() - t0) * 1000


def _dedupe(evidences: list[Evidence]) -> list[Evidence]:
    """Deux pieces de meme nom produiraient le meme evidence_id : on suffixe."""
    seen: dict[str, int] = {}
    out = []
    for e in evidences:
        n = seen.get(e.evidence_id, 0)
        seen[e.evidence_id] = n + 1
        out.append(e if n == 0 else e.model_copy(update={"evidence_id": f"{e.evidence_id}-{n + 1}"}))
    return out


def process_claim(raw_claim: dict, policies: list[dict], base_dir: Path, *, use_dense: bool = True,
                  arbiter: Callable[..., Decision] | None = None, parallel: bool = True,
                  ml_score: float | None = None, image_detector=None) -> ClaimResult:
    """`image_detector` : detecteur a utiliser pour les photos (None = YOLO par defaut ; un objet qui
    leve une exception simule un modele indisponible)."""
    t_start = time.perf_counter()
    arbiter = arbiter or arbiter_mod.decide
    steps: list[StepTrace] = []
    errors: list[ErrorState] = []
    claim_id = str(raw_claim.get("claim_id") or "UNKNOWN") if isinstance(raw_claim, dict) else "UNKNOWN"

    # 1) Reception
    intake, err, ms = _timed("intake", validate_claim, raw_claim, policies, base_dir)
    if intake is None:
        steps.append(StepTrace("intake", ErrorState.INVALID_INPUT.value, ms, [err]))
        intake_status, intake_issues = ErrorState.INVALID_INPUT.value, [err]
    else:
        steps.append(StepTrace("intake", intake.status, ms, intake.issues))
        intake_status, intake_issues = intake.status, intake.issues
        errors += intake.errors

    # 2) Specialistes en parallele (seulement si le dossier est exploitable)
    evidences: list[Evidence] = []
    if intake is not None and intake.usable:
        jobs: list[tuple[str, Callable, tuple]] = [("form", analyze_form, (intake,))]
        for a in intake.attachments:
            if not a.exists:
                continue
            if a.modality == "image":
                jobs.append((f"image:{a.ref}", analyze_image, (a.path, a.ref, image_detector)))
            elif a.modality == "document":
                jobs.append((f"document:{a.ref}", analyze_document, (a.path, a.ref)))

        if parallel:
            with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
                futures = [pool.submit(_timed, n, fn, *args) for n, fn, args in jobs]
                results = [f.result() for f in futures]
        else:
            results = [_timed(n, fn, *args) for n, fn, args in jobs]

        for (name, _, _), (out, err, ms) in zip(jobs, results):
            if err is not None:
                steps.append(StepTrace(name, ErrorState.EXTRACTION_FAILED.value, ms, [err]))
                errors.append(ErrorState.EXTRACTION_FAILED)
                continue
            if name == "form":
                evidences += out
                steps.append(StepTrace(name, "ok", ms))
            else:
                evidences += out.evidences
                steps.append(StepTrace(name, out.status, ms, out.issues))
                if out.status != "ok":
                    try:
                        errors.append(ErrorState(out.status))
                    except ValueError:
                        errors.append(ErrorState.EXTRACTION_FAILED)
    evidences = _dedupe(evidences)

    # 3) Contrat et fraude en parallele (lisent uniquement les preuves)
    contract_trace: dict = {}
    with ThreadPoolExecutor(max_workers=2) as pool:
        f_contract = pool.submit(_timed, "contract", retrieve_clauses, evidences, use_dense)
        f_fraud = pool.submit(_timed, "fraud", score_fraud, evidences, ml_score)
        (c_out, c_err, c_ms), (fr_out, fr_err, fr_ms) = f_contract.result(), f_fraud.result()
    if c_err is None:
        contract_evs, contract_trace = c_out
        evidences += contract_evs
        steps.append(StepTrace("contract", "ok", c_ms, [f"mode={next(iter(contract_trace.values()))['mode']}"]
                               if contract_trace else []))
    else:
        steps.append(StepTrace("contract", ErrorState.EXTRACTION_FAILED.value, c_ms, [c_err]))
        errors.append(ErrorState.EXTRACTION_FAILED)
    if fr_err is None:
        fraud = fr_out.fraud
        steps.append(StepTrace("fraud", fr_out.risk, fr_ms, fraud.signals))
    else:
        from vericlaim.schemas import Fraud
        fraud = Fraud(score=0.0, signals=[f"fraud_agent_failed: {fr_err}"])
        steps.append(StepTrace("fraud", ErrorState.EXTRACTION_FAILED.value, fr_ms, [fr_err]))
        errors.append(ErrorState.EXTRACTION_FAILED)

    # 4) Coherence
    consistency, err, ms = _timed("consistency", audit, evidences)
    if consistency is None:
        from vericlaim.schemas import Consistency
        consistency = Consistency(status="ambiguous", issues=[f"consistency_agent_failed: {err}"])
    steps.append(StepTrace("consistency", consistency.status, ms, consistency.issues))

    # 5) EvidenceStore valide contre le contrat JSON de l'organisateur
    store = EvidenceStore(claim_id=claim_id, evidences=evidences, fraud=fraud, consistency=consistency)
    store_json = store.model_dump(mode="json")
    _, err, ms = _timed("schema", validate_evidence_store_json, store_json)
    steps.append(StepTrace("schema", "ok" if err is None else ErrorState.INVALID_INPUT.value, ms,
                           [err] if err else []))

    # 6) Arbitre aveugle : il ne recoit qu'une copie reconstruite depuis le JSON du store.
    blind_store = EvidenceStore.model_validate(json.loads(json.dumps(store_json)))
    t0 = time.perf_counter()
    decision, journal = decide_with_validation(blind_store, clause_ids(), arbiter)
    steps.append(StepTrace("arbiter+citations", decision.route, (time.perf_counter() - t0) * 1000,
                           [str(j) for j in journal if j["status"] != "valid"]))

    # 7) Regles du coordinateur apres decision
    if intake is None or not intake.usable:
        decision = decision.model_copy(update={
            "decision": "undetermined", "route": "human_review", "needs_human_review": True,
            "explanation": "Dossier invalide (" + "; ".join(intake_issues) + "). Revue humaine.",
            "confidence": min(decision.confidence, 0.5)})
    elif decision.decision == "covered" and decision.route == "automatic" and \
            any(e in (ErrorState.LOW_QUALITY, ErrorState.EXTRACTION_FAILED) for e in errors):
        decision = decision.model_copy(update={
            "route": "human_review", "needs_human_review": True,
            "explanation": decision.explanation + " Une piece n'a pas pu etre analysee entierement : "
                                                  "validation humaine."})
    merged = list(dict.fromkeys(list(decision.errors) + errors +
                                ([ErrorState.NEEDS_HUMAN_REVIEW] if decision.needs_human_review else [])))
    decision = decision.model_copy(update={"errors": merged})

    # 8) Lettre (a partir de la decision seule)
    letter, err, ms = _timed("letter", write_letter, decision)
    steps.append(StepTrace("letter", "ok" if err is None else "failed", ms, [err] if err else []))

    return ClaimResult(claim_id, intake_status, store, decision, letter or "", steps, journal,
                       contract_trace, (time.perf_counter() - t_start) * 1000)
