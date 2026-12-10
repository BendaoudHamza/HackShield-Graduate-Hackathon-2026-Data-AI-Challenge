"""Measure the existing adjudication pipeline against independent fixture labels."""

from __future__ import annotations

import json
import subprocess
from collections import Counter
from collections.abc import Iterable, Sequence
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from statistics import mean, median, quantiles
from tempfile import TemporaryDirectory
from time import perf_counter

from scripts.build_report import validate_metrics
from vericlaim import __version__
from vericlaim.adjudicator import AdjudicationRefused, decide
from vericlaim.agents import image
from vericlaim.config import DATA_DIR, REPO_ROOT, Settings
from vericlaim.consistency import audit_consistency
from vericlaim.contract.analysis import DEFAULT_TOP_K, ContractAnalyzer
from vericlaim.fraud import replace_assessments, score_fraud
from vericlaim.intake import RawClaim, load_claim_file, load_policies
from vericlaim.models.decision import CoverageDecision, FraudRisk, Route
from vericlaim.models.evidence import EvidenceStatus, EvidenceStore, SourceType
from vericlaim.models.intake import IntakeStatus
from vericlaim.models.processing import ProcessingResult, StepStatus
from vericlaim.pipeline import Orchestrator
from vericlaim.validation import EvidenceStoreValidationError, validate_evidence_store


_DECISIONS = ["covered", "not_covered", "undetermined"]
_ESTIMATE_FIELDS = {
    "amount_eur": "ev-pdf-estimate-amount",
    "estimate_date": "ev-pdf-estimate-date",
    "zones": "ev-pdf-estimate-zones",
}
_DEV_ESTIMATE_PATH = DATA_DIR / "sample-claim" / "repair-estimate.txt"
# Per-agent stages always reported (0 when nothing failed); other crashed steps are added when they occur.
_STAGES = ["intake", "document_extraction", "image_analysis", "citation_validation"]
_DEGRADED_EVIDENCE = {
    "document_extraction": ("ev-pdf-", {EvidenceStatus.EXTRACTION_FAILED, EvidenceStatus.LOW_QUALITY}),
    "image_analysis": ("ev-image-", {EvidenceStatus.EXTRACTION_FAILED, EvidenceStatus.LOW_QUALITY,
                                     EvidenceStatus.SKIPPED}),
}


def _fraction(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


def _rate(matches: Iterable[bool]) -> float | None:
    values = list(matches)
    return _fraction(sum(values), len(values))


def _classification_metrics(pairs: Iterable[tuple[bool, bool]]) -> dict:
    counts = Counter(pairs)
    tp, fp = counts[True, True], counts[False, True]
    tn, fn = counts[False, False], counts[True, False]
    return {
        "precision": _fraction(tp, tp + fp),
        "recall": _fraction(tp, tp + fn),
        "f1": _fraction(2 * tp, 2 * tp + fp + fn),
        "tp": tp, "fp": fp, "tn": tn, "fn": fn,
    }


def _extract_fields(store: EvidenceStore | None) -> dict:
    fields = {}
    for field, evidence_id in _ESTIMATE_FIELDS.items():
        evidence = store.get(evidence_id) if store is not None else None
        fields[field] = (evidence.attributes or {}).get(field) if evidence is not None else None
    return fields


def _expected_extraction(raw: RawClaim, label: dict) -> dict | None:
    if "expected_extraction" in label:
        return label["expected_extraction"]
    attachments = raw.data.get("attachments")
    if "coverage_decision" in label and isinstance(attachments, list) and any(
        isinstance(path, str) and (raw.base_dir / path).resolve() == _DEV_ESTIMATE_PATH for path in attachments
    ):
        # Independent transcription of the repair estimate shared by three dev claims.
        return {"amount_eur": 1850.0, "estimate_date": "2026-11-18",
                "zones": ["aile avant gauche", "portiere avant gauche"]}
    return None


def _degraded_stages(result: ProcessingResult) -> list[str]:
    """Stages that ran but handed on degraded input: a rejected or low-quality intake, failed or poor evidence."""
    stages = []
    if result.intake_status in (IntakeStatus.INVALID_INPUT, IntakeStatus.LOW_QUALITY):
        stages.append("intake")
    evidences = result.evidence_store.evidences if result.evidence_store is not None else []
    for stage, (prefix, statuses) in _DEGRADED_EVIDENCE.items():
        if any(e.evidence_id.startswith(prefix) and e.status in statuses for e in evidences):
            stages.append(stage)
    return stages


def _evaluate_case(raw: RawClaim, label: dict, orchestrator: Orchestrator, contract_clauses: list[str]) -> dict:
    start = perf_counter()
    result = orchestrator.process_claim(raw.data, base_dir=raw.base_dir, source_ref=raw.source_ref)
    failures = [step.name for step in result.steps if step.status == StepStatus.FAILED]
    failures.extend(error.source for error in result.errors if error.code == "step_failed")
    failures.extend(_degraded_stages(result))
    store = result.evidence_store
    outcome = None
    failure_reason = None
    if store is None:
        failure_reason = " ".join(error.message for error in result.errors)
        if not failures:
            failures.append("intake")
    else:
        consistency = audit_consistency(store)
        fraud = score_fraud(store, consistency)
        assessed = replace_assessments(store, consistency, fraud)
        try:
            validated = validate_evidence_store(assessed)
        except EvidenceStoreValidationError as exc:
            failures.append("evidence_validation")
            failure_reason = str(exc)
        else:
            try:
                outcome = decide(validated, error_states=result.error_states, contract_clauses=contract_clauses)
            except AdjudicationRefused as exc:
                failures.append("adjudication")
                failure_reason = exc.reason
    latency_ms = (perf_counter() - start) * 1000

    decision = outcome.decision if outcome is not None else None
    citations = decision.citations if decision else []
    if outcome is not None and outcome.rejected is not None:
        failures.append("citation_validation")
        citations = outcome.rejected.decision["citations"]
        failure_reason = " ".join(problem.message for problem in outcome.rejected.problems)

    expected_decision = CoverageDecision(label["expected_decision"] if "expected_decision" in label
                                         else label["coverage_decision"])
    expected_route = Route(label["expected_route"] if "expected_route" in label else label["route"])
    expected_risk = FraudRisk(label["expected_fraud_risk"] if "expected_fraud_risk" in label else label["fraud_risk"])
    required_citations = label["required_citations"]
    expected_extraction = _expected_extraction(raw, label)
    extracted = _extract_fields(store)
    contract_evidence = store.by_source(SourceType.CONTRACT) if store else []
    return {
        "claim_id": label["claim_id"],
        "expected_decision": expected_decision.value,
        "predicted_decision": decision.decision.value if decision else None,
        "expected_route": expected_route.value,
        "predicted_route": decision.route.value if decision else None,
        "expected_fraud_risk": expected_risk.value,
        "predicted_fraud_risk": decision.fraud_risk.value if decision else None,
        "fraud_score": decision.fraud_score if decision else None,
        "needs_fraud_review": label.get("needs_fraud_review", expected_route == Route.FRAUD_REVIEW),
        "needs_human_review": decision.needs_human_review if decision else None,
        "required_citations": required_citations,
        "predicted_citations": citations,
        "citations_exact": set(required_citations).issubset(citations),
        "citation_valid": outcome.accepted if outcome is not None else None,
        "expected_extraction": expected_extraction,
        "extracted": extracted,
        "extraction_exact": extracted == expected_extraction if expected_extraction is not None else None,
        "ocr_dependent": label.get("ocr_dependent", False),
        "image_ablation_sensitive": label.get("image_ablation_sensitive", False),
        "latency_ms": latency_ms,
        "stage_failures": list(dict.fromkeys(failures)),
        "ab_evidences": store.by_source(SourceType.IMAGE) if store else [],
        "retrieval_ranks": {
            ev.evidence_id: ((ev.attributes or {}).get("retrieval") or {}).get("rank")
            for ev in contract_evidence if ev.evidence_id.startswith("ev-contract-c-")
        },
        "reason": decision.explanation if decision else failure_reason,
    }


def _split_metrics(cases: list[dict]) -> dict:
    decisions = Counter((case["expected_decision"], case["predicted_decision"]) for case in cases)
    latencies = [case["latency_ms"] for case in cases]
    p95 = quantiles(latencies, n=20, method="inclusive")[-1] if len(latencies) > 1 else latencies[0]
    failures = Counter(stage for case in cases for stage in case["stage_failures"])
    # Cases per stage with a crash or a degraded output (failed, low-quality or skipped evidence).
    stage_failures = {stage: failures[stage] for stage in _STAGES} | dict(failures)
    return {
        "case_count": len(cases),
        "decision_accuracy": _rate(case["predicted_decision"] == case["expected_decision"] for case in cases),
        "route_accuracy": _rate(case["predicted_route"] == case["expected_route"] for case in cases),
        "citation_exact_accuracy": _rate(case["citations_exact"] for case in cases),
        "human_review_rate": _rate(case["needs_human_review"] is True for case in cases),
        "fraud_review_rate": _rate(case["predicted_route"] == Route.FRAUD_REVIEW for case in cases),
        "invalid_citation_rate": _rate(case["citation_valid"] is False for case in cases
                                       if case["citation_valid"] is not None),
        "extraction_accuracy": _rate(case["extraction_exact"] for case in cases if case["extraction_exact"] is not None),
        "ocr_accuracy": _rate(case["extraction_exact"] is True for case in cases if case["ocr_dependent"]),
        "retrieval_recall_at_k": {
            "k": DEFAULT_TOP_K,
            "recall": _rate(rank is not None and rank <= DEFAULT_TOP_K
                            for case in cases for rank in case["retrieval_ranks"].values()),
        },
        "fraud_review_metrics": _classification_metrics(
            (case["needs_fraud_review"], case["predicted_route"] == Route.FRAUD_REVIEW) for case in cases
        ),
        "confusion_matrix": {
            "labels": _DECISIONS.copy(),
            "matrix": [[decisions[expected, predicted] for predicted in _DECISIONS] for expected in _DECISIONS],
        },
        "unadjudicated_count": sum(case["predicted_decision"] is None for case in cases),
        "latency_ms": {"p50": round(median(latencies), 3), "p95": round(p95, 3), "mean": round(mean(latencies), 3)},
        "stage_failures": stage_failures,
    }


def evaluate_split(
    claims_path: Path,
    policies_path: Path,
    labels: list[dict],
    *,
    allowed_root: Path,
    use_image: bool = True,
    ocr_lang: str = "eng",
) -> tuple[dict, list[dict]]:
    """Evaluate a labeled split offline, preserving the claim file's order."""
    claims = load_claim_file(claims_path)
    policies = load_policies(policies_path)
    by_id = {label["claim_id"]: label for label in labels}
    if len(by_id) != len(labels):
        raise ValueError("Evaluation labels contain duplicate claim IDs")
    claim_ids = [raw.data.get("claim_id") if isinstance(raw.data, dict) else None for raw in claims]
    if len(claim_ids) != len(by_id) or set(claim_ids) != by_id.keys():
        raise ValueError("Evaluation claims and labels must have matching unique claim IDs")

    with TemporaryDirectory(prefix="vericlaim-eval-") as runs_dir:
        settings = Settings(llm_api_key=None, llm_model=None, embedding_model=None, ocr_lang=ocr_lang,
                            runs_dir=Path(runs_dir))
        analyzer = ContractAnalyzer.default(settings)
        orchestrator = Orchestrator(
            policies=policies, allowed_root=allowed_root, settings=settings,
            image_extractor=image.extractor(settings) if use_image else None,
            contract_analyzer=analyzer,
        )
        contract_clauses = analyzer.index.ids
        cases = [_evaluate_case(raw, by_id[claim_id], orchestrator, contract_clauses)
                 for raw, claim_id in zip(claims, claim_ids, strict=True)]
    return _split_metrics(cases), cases


def compute_threshold_sweep(
    heldout_cases: list[dict],
    thresholds: Sequence[float] = (0.30, 0.35, 0.40, 0.45, 0.50, 0.55, 0.60, 0.65, 0.70),
) -> list[dict]:
    """Compare score-only referrals among cases eligible for fraud triage."""
    eligible = [
        case for case in heldout_cases
        if case["fraud_score"] is not None
        and case["predicted_fraud_risk"] != FraudRisk.UNKNOWN
        and case["predicted_decision"] != CoverageDecision.NOT_COVERED
    ]
    rows = []
    for threshold in thresholds:
        scores = _classification_metrics(
            (case["needs_fraud_review"], case["fraud_score"] >= threshold) for case in eligible
        )
        flagged = scores.pop("tp") + scores["fp"]
        del scores["tn"]
        rows.append({"threshold": threshold, **scores, "flagged": flagged})
    return rows


def _ablation_metrics(split: dict, cases: list[dict]) -> dict:
    sensitive = [case for case in cases if case["image_ablation_sensitive"]]
    # Sensitive cases include both fraud referrals and ordinary visibility reviews.
    caught = sum(case["predicted_decision"] == case["expected_decision"]
                 and case["predicted_route"] == case["expected_route"] for case in sensitive)
    return {
        "decision_accuracy": split["decision_accuracy"],
        "route_accuracy": split["route_accuracy"],
        "fraud_review_f1": split["fraud_review_metrics"]["f1"],
        "ablation_sensitive_caught": caught,
        "ablation_sensitive_total": len(sensitive),
        "ab_agreement_rate": image.ab_agreement_rate(ev for case in cases for ev in case["ab_evidences"]),
    }


def _error_analysis(cases: list[dict]) -> dict:
    errors = {
        "false_positives": [],
        "false_negatives": [],
        "unmeasured_errors": [
            "Damage recognition on real photos with varying angles, lighting, or occlusion.",
            "OCR failure rates across real workshops, layouts, scan quality, and languages.",
            "Detection of coordinated fabrications across otherwise consistent claim evidence.",
            "Fraud prevalence, referral outcomes, and payout impact on real claims.",
        ],
    }
    for case in cases:
        expected = case["needs_fraud_review"]
        predicted = case["predicted_route"] == Route.FRAUD_REVIEW
        if expected != predicted:
            kind = "false_negatives" if expected else "false_positives"
            errors[kind].append({
                "claim_id": case["claim_id"],
                "expected": case["expected_route"],
                "predicted": case["predicted_route"] or "No accepted decision",
                "reason": case["reason"],
            })
    return errors


def _read_json(path: Path) -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8"))


def _git_revision(*args: str) -> str:
    try:
        result = subprocess.run(["git", *args], cwd=REPO_ROOT, check=True, capture_output=True, text=True)
    except (OSError, subprocess.CalledProcessError):
        return "unknown"
    return result.stdout.strip() or "unknown"


def run_evaluation(*, output_dir: Path | None = None, generate_charts: bool = True) -> dict:
    """Evaluate both splits and the held-out image ablation, then validate the report payload."""
    dev_dir = DATA_DIR / "synthetic-dataset"
    heldout_dir = DATA_DIR / "heldout"
    manifest = heldout_dir / "MANIFEST.sha256"
    heldout_labels = _read_json(heldout_dir / "labels.json")
    dev, dev_cases = evaluate_split(
        dev_dir / "claims.json", dev_dir / "policies.json", _read_json(dev_dir / "expected-results.json"),
        allowed_root=DATA_DIR,
    )
    heldout, heldout_cases = evaluate_split(
        heldout_dir / "claims.json", heldout_dir / "policies.json", heldout_labels, allowed_root=heldout_dir,
    )
    without_image, without_image_cases = evaluate_split(
        heldout_dir / "claims.json", heldout_dir / "policies.json", heldout_labels,
        allowed_root=heldout_dir, use_image=False,
    )
    metrics = {
        "metadata": {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "git_commit": _git_revision("rev-parse", "HEAD"),
            "heldout_manifest_sha256": sha256(manifest.read_bytes()).hexdigest(),
            "heldout_commit": _git_revision("log", "-1", "--format=%H", "--", manifest.relative_to(REPO_ROOT).as_posix()),
            "pipeline_version": __version__,
            "api_cost_eur": 0.0,
            "offline_verified": True,
        },
        "splits": {"dev": dev, "heldout": heldout},
        "threshold_sweep": compute_threshold_sweep(heldout_cases),
        "image_ablation": {
            "with_image": _ablation_metrics(heldout, heldout_cases),
            "without_image": _ablation_metrics(without_image, without_image_cases),
        },
        "error_analysis": _error_analysis(heldout_cases),
        "citation_mismatches": [
            {
                "claim_id": case["claim_id"],
                "expected_citations": case["required_citations"],
                "predicted_citations": case["predicted_citations"],
                "note": "Missing required citations: " + ", ".join(
                    citation for citation in case["required_citations"] if citation not in case["predicted_citations"]
                ),
            }
            for case in heldout_cases if not case["citations_exact"]
        ],
        "per_case": {
            name: [{key: value for key, value in case.items() if key != "ab_evidences"} for case in cases]
            for name, cases in (("dev", dev_cases), ("heldout", heldout_cases),
                                ("heldout_without_image", without_image_cases))
        },
    }
    if output_dir is None:
        return validate_metrics(metrics)

    output_dir.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output_dir, prefix=".eval-") as staging_dir:
        staging = Path(staging_dir)
        charts = {}
        if generate_charts:
            from vericlaim.eval.charts import write_charts

            charts = write_charts(metrics, staging / "charts")
            metrics["charts"] = {name: path.relative_to(staging).as_posix() for name, path in charts.items()}
        validate_metrics(metrics)
        staged_metrics = staging / "metrics.json"
        staged_metrics.write_text(json.dumps(metrics, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        for chart in charts.values():
            target = output_dir / chart.relative_to(staging)
            target.parent.mkdir(exist_ok=True)
            chart.replace(target)
        staged_metrics.replace(output_dir / "metrics.json")
    return metrics
