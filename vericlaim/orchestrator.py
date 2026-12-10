"""Deterministic orchestrator: a static graph of stages with explicit error states.

    intake -> form_agent -> {document_agent, image_agent} (parallel, with timeouts)
           -> contract_reasoner -> consistency_auditor -> fraud_aggregator
           -> arbiter (EvidenceStore copy only) -> citation_validator -> [fallback if invalid]

No language model decides which steps run. Every stage records a StageResult; an exception or timeout in one
stage degrades the file (and routes it to human review) but never stops the graph.
"""

from __future__ import annotations

import json
import subprocess
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from dataclasses import dataclass, field
from pathlib import Path

from vericlaim.arbiter.arbiter import PIPELINE_VERSION, arbitrate
from vericlaim.audit.consistency import run_auditor
from vericlaim.citations.validator import ValidationReport, validate_decision
from vericlaim.contract.index import ContractIndex
from vericlaim.contract.reasoner import run_reasoner
from vericlaim.fraud.aggregator import run_fraud
from vericlaim.ingest.adapters import ClaimLoadError, LoadedClaim, load_claims, load_policies, now_iso
from vericlaim.letter.template import render_letter
from vericlaim.models import Decision, Evidence, EvidenceStore, Policy, Reason, StageResult
from vericlaim.specialists.document import run_document
from vericlaim.specialists.form import run_form
from vericlaim.specialists.image import run_image

DOC_TYPES = {"text", "pdf_text", "pdf_scanned"}
IMAGE_TYPES = {"svg", "raster"}


@dataclass
class RunConfig:
    use_detector: bool = True
    duplicate_signal: bool = False  # off for the kit (docs/DECISIONS.md D-08)
    specialist_timeout_s: float = 60.0
    llm: bool = False


@dataclass
class ClaimResult:
    store: EvidenceStore
    decision: Decision
    validation: ValidationReport
    trace: dict = field(default_factory=dict)


def _timed(stages: list[StageResult], name: str, fn: Callable, *args):
    """Run a stage; on exception record a failed StageResult and return None."""
    t0 = time.perf_counter()
    try:
        out = fn(*args)
    except Exception as exc:  # a stage must never crash the graph
        stages.append(StageResult(stage=name, status="failed", error_state="extraction_failed",
                                  message=f"{type(exc).__name__}: {exc}",
                                  duration_ms=round((time.perf_counter() - t0) * 1000, 2)))
        return None
    ms = round((time.perf_counter() - t0) * 1000, 2)
    if isinstance(out, tuple) and out and isinstance(out[-1], StageResult):
        out[-1].duration_ms = ms
        stages.append(out[-1])
    elif hasattr(out, "stage") and isinstance(out.stage, StageResult):
        out.stage.duration_ms = ms
        stages.append(out.stage)
    return out


DECLARED_FAMILY = {"image": IMAGE_TYPES, "pdf": DOC_TYPES, "document": DOC_TYPES}  # .txt declared pdf is ok (D-07)


def _type_mismatch(att) -> bool:
    """The content says one kind of file, the claim (or the extension) says another: e.g. a JPG named .pdf."""
    family = DECLARED_FAMILY.get(att.declared_type or "")
    return bool(family) and att.readable and att.detected_type != "unknown" and att.detected_type not in family


def _route(att) -> str:
    if att.detected_type in DOC_TYPES:
        return "document"
    if att.detected_type in IMAGE_TYPES:
        return "image"
    if not att.exists:  # missing file: route by declared type so the right agent reports it
        return "image" if att.declared_type == "image" else "document"
    return "unsupported"


def _fallback_decision(store: EvidenceStore, rejected: Decision, report: ValidationReport) -> Decision:
    anchor = next((i for i in ("ev-form-attachments", "ev-intake-error", "ev-form-incident-date") if store.get(i)),
                  store.evidences[0].evidence_id if store.evidences else None)
    errors = list(dict.fromkeys([*rejected.error_states, "citation_invalid", "needs_human_review"]))
    return Decision(
        claim_id=store.claim_id, decision="undetermined", route="human_review", fraud_score=store.fraud.score,
        fraud_risk=store.fraud.risk_level, fraud_signals=list(store.fraud.signals), eligible_amount_eur=None,
        citations=[anchor] if anchor else [], confidence=0.0, needs_human_review=True,
        explanation="The automatic decision was rejected by the citation validator and is not shipped; the file "
                    "is sent to a claims handler. Validation errors: " + " | ".join(report.errors[:5]),
        explanation_fr="La decision automatique a ete rejetee par le validateur de citations ; le dossier est "
                       "transmis a un gestionnaire.",
        reasons=[Reason(rule_id="V_citation_invalid", statement="Automatic decision rejected by the citation "
                        "validator.", evidence_ids=[anchor] if anchor else ["ev-form-attachments"])],
        error_states=errors, status_messages=report.errors, pipeline_version=PIPELINE_VERSION)


def run_claim(loaded: LoadedClaim | ClaimLoadError, policies: dict[str, Policy], index: ContractIndex,
              config: RunConfig | None = None, detector=None,
              history_hashes: dict[str, str] | None = None,
              photo_history: list[dict] | None = None, detector_reason: str | None = None) -> ClaimResult:
    config = config or RunConfig()
    t_start = time.perf_counter()
    stages: list[StageResult] = []
    evidences: list[Evidence] = []

    if isinstance(loaded, ClaimLoadError):
        stages.append(StageResult(stage="intake", status="failed", error_state="invalid_input",
                                  message=loaded.message))
        evidences.append(Evidence(evidence_id="ev-intake-error", source_type="form", source_ref="claims.json",
                                  claim=f"The claim form is invalid: {loaded.message}.", confidence=1.0,
                                  attributes={"error": loaded.message}, produced_by="intake", method="rule"))
        store = EvidenceStore(claim_id=loaded.claim_id, evidences=evidences, stage_results=stages)
        fa, st = run_fraud(store)
        store.fraud = fa.model_copy(update={"risk_level": "unknown", "assessable": False})
        stages.append(st)
    else:
        claim = loaded.claim
        stages.append(StageResult(stage="intake", status="ok", message=f"{len(claim.attachments)} attachment(s) "
                                  f"from {claim.source_schema}"))
        form_out = _timed(stages, "form_agent", run_form, claim, policies)
        if form_out:
            evidences += form_out.evidences

        jobs, doc_n, img_n = [], 0, 0
        for att in claim.attachments:
            kind = _route(att)
            if _type_mismatch(att):
                msg = f"{att.path}: declared as {att.declared_type} but the content is {att.detected_type}"
                stages.append(StageResult(stage="intake", status="degraded", error_state="invalid_input",
                                          attachment_id=att.attachment_id, message=f"{msg}; analysed by content"))
                evidences.append(Evidence(
                    evidence_id=f"ev-intake-type-mismatch-{att.attachment_id}", source_type="form",
                    source_ref=f"claim.json#/attachments/{att.attachment_id}", confidence=1.0, produced_by="intake",
                    claim=f"Attachment {att.path} is declared as {att.declared_type} but its content is "
                          f"{att.detected_type}; it was analysed according to its content.",
                    attributes={"attachment_id": att.attachment_id, "declared_type": att.declared_type,
                                "detected_type": att.detected_type, "type_mismatch": True}, method="rule"))
            if kind == "document":
                doc_n += 1
                jobs.append(("document_agent", run_document, (att, doc_n)))
            elif kind == "image":
                img_n += 1
                jobs.append(("image_agent", run_image, (att, img_n, detector, detector_reason)))
            else:
                why = loaded.notes.get(att.attachment_id) or "unsupported file type"
                stages.append(StageResult(stage="intake", status="degraded", error_state="invalid_input",
                                          attachment_id=att.attachment_id, message=f"{att.path}: {why}"))
                evidences.append(Evidence(
                    evidence_id=f"ev-intake-unsupported-{att.attachment_id}", source_type="form",
                    source_ref=f"claim.json#/attachments/{att.attachment_id}", confidence=1.0, produced_by="intake",
                    claim=f"Attachment {att.path} could not be analysed: {why}.",
                    attributes={"attachment_id": att.attachment_id, "readable": False, "reason": why},
                    method="rule"))
        with ThreadPoolExecutor(max_workers=4) as pool:
            # each job records its stage in its own list, merged in attachment order: stable trace across runs
            futures = []
            for name, fn, args in jobs:
                own: list[StageResult] = []
                futures.append((name, own, pool.submit(_timed, own, name, fn, *args)))
            for name, own, fut in futures:
                try:
                    out = fut.result(timeout=config.specialist_timeout_s)
                    stages += own
                except FutureTimeout:
                    stages.append(StageResult(stage=name, status="failed", error_state="extraction_failed",
                                              message=f"timeout after {config.specialist_timeout_s}s"))
                    continue
                if out:
                    evidences += out.evidences

        store = EvidenceStore(claim_id=claim.claim_id, evidences=evidences, stage_results=stages)
        reasoner_out = _timed(stages, "contract_reasoner", run_reasoner, store, index)
        if reasoner_out:
            for e in reasoner_out.evidences:
                store.add(e)
        audit_out = _timed(stages, "consistency_auditor", run_auditor, store)
        if audit_out:
            derived, report, _ = audit_out
            for e in derived:
                store.add(e)
            store.consistency = report
        fraud_out = _timed(stages, "fraud_aggregator", run_fraud, store,
                           history_hashes if config.duplicate_signal else None,
                           photo_history if config.duplicate_signal else None)
        if fraud_out:
            store.fraud = fraud_out[0]
        store.stage_results = stages

    # Blind boundary: the arbiter gets a deserialised copy of the store - data only, no file handles or paths
    # it could open, and no reference to the claim object.
    blind_copy = EvidenceStore.model_validate_json(store.model_dump_json())
    t0 = time.perf_counter()
    decision = arbitrate(blind_copy)
    stages.append(StageResult(stage="arbiter", status="ok", message=f"{decision.decision}/{decision.route}",
                              duration_ms=round((time.perf_counter() - t0) * 1000, 2)))
    t0 = time.perf_counter()
    report = validate_decision(decision, store, index)
    if not report.valid:
        rejected = decision
        decision = _fallback_decision(store, rejected, report)
        stages.append(StageResult(stage="citation_validator", status="failed", error_state="citation_invalid",
                                  message="; ".join(report.errors[:3]),
                                  duration_ms=round((time.perf_counter() - t0) * 1000, 2)))
    else:
        stages.append(StageResult(stage="citation_validator", status="ok",
                                  message=f"valid ({sum(report.checks.values())} checks)",
                                  duration_ms=round((time.perf_counter() - t0) * 1000, 2)))
    store.stage_results = stages

    trace = {
        "claim_id": store.claim_id,
        "stages": [s.model_dump(mode="json") for s in stages],
        "total_ms": round((time.perf_counter() - t_start) * 1000, 2),
        "validation": {"valid": report.valid, "errors": report.errors, "checks": report.checks,
                       "regenerations": 0},
        "llm": {"calls": 0, "tokens_in": 0, "tokens_out": 0, "regenerations": 0},
        "cost_eur": 0.0,
    }
    return ClaimResult(store, decision, report, trace)


def _git_commit() -> str | None:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True,
                              cwd=Path(__file__).parent, timeout=5).stdout.strip() or None
    except Exception:
        return None


def _portable(path) -> str | None:
    """A path as recorded in run.json: relative to the repository when inside it (no local user paths)."""
    if path is None:
        return None
    p = Path(path).resolve()
    root = Path(__file__).resolve().parents[1]
    return p.relative_to(root).as_posix() if p.is_relative_to(root) else p.name


def write_result(res: ClaimResult, d: Path) -> None:
    """decision.json, evidence_store.json, trace.json (docs/PLAN.md §4.2) and the draft letter, LF line endings."""
    d.mkdir(parents=True, exist_ok=True)
    files = {"decision.json": res.decision.model_dump_json(indent=2),
             "evidence_store.json": res.store.model_dump_json(indent=2),
             "trace.json": json.dumps(res.trace, indent=2),
             "letter_fr.md": render_letter(res.decision, res.store)}
    for name, text in files.items():
        (d / name).write_text(text, encoding="utf-8", newline="\n")


def run_batch(claims_path: str | Path, policies_path: str | Path | None, out_dir: str | Path | None = None,
              config: RunConfig | None = None, contract_path: str | Path | None = None) -> list[ClaimResult]:
    config = config or RunConfig()
    index = ContractIndex(contract_path) if contract_path else ContractIndex()
    policies = load_policies(policies_path)
    detector, detector_reason = None, "vision disabled by configuration"
    if config.use_detector:
        from vericlaim.specialists.vision_yolo import load_detector_checked

        detector, detector_reason = load_detector_checked()
    history: dict[str, str] = {}
    photo_history: list[dict] = []  # claim history for cross-claim signals (D-08, D-20)
    results = []
    for loaded in load_claims(claims_path):
        res = run_claim(loaded, policies, index, config, detector, history, photo_history, detector_reason)
        results.append(res)
        if isinstance(loaded, LoadedClaim):
            sha_of = {a.attachment_id: a.sha256 for a in loaded.claim.attachments}
            for a in loaded.claim.attachments:
                if a.sha256:
                    history.setdefault(a.sha256, loaded.claim.claim_id)
            for img in res.store.by_source("image"):
                if ph := img.attributes.get("phash"):
                    photo_history.append({"phash": ph, "sha256": sha_of.get(img.attributes.get("attachment_id")),
                                          "claim_id": loaded.claim.claim_id, "ref": img.source_ref.split("#")[0]})
    if out_dir:
        out = Path(out_dir)
        for res in results:
            write_result(res, out / res.store.claim_id)
        (out / "run.json").write_text(json.dumps({
            "pipeline_version": PIPELINE_VERSION, "git_commit": _git_commit(), "started_at": now_iso(),
            "n_claims": len(results), "llm": config.llm, "detector": getattr(detector, "weights", None) and
            str(Path(detector.weights).name), "detector_sha256": getattr(detector, "sha256", None),
            "detector_status": detector_reason, "duplicate_signal": config.duplicate_signal,
            "claims": _portable(claims_path), "policies": _portable(policies_path)}, indent=2), encoding="utf-8",
            newline="\n")
    return results
