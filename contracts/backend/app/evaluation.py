"""Harness d'évaluation expérimentale de VeriClaim.

Protocole (conforme RESULTS_EXPECTATIONS.md et EVALUATOR_GUIDE.md) :
  - exécute les 4 cas officiels `data/synthetic-dataset/` + le dossier de
    démonstration + 5 cas étendus `data/evaluation/` (contrat expiré,
    faux positif, document illisible, contradictions, fraude forte) ;
  - compare les décisions/routages/citations aux étiquettes attendues ;
  - mesure latence et validité des citations sur l'EvidenceStore réel ;
  - rejoue le contrôle du schéma JSON officiel pour chaque dossier ;
  - agrège les métriques du modèle de fraude sur son split de test
    (données Kaggle réelles) — séparées des métriques du système global.

Le jeu d'évaluation est chargé depuis les fichiers du dépôt (étiquettes
publiques pour le développement) ; les métriques de réglage du modèle ML
proviennent de son split de test dédié, jamais du jeu de démonstration.
"""
from __future__ import annotations

import json
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.config import settings
from app.pipeline.context import DocumentInfo
from app.pipeline.evidence import validate_store_dict
from app.pipeline.orchestrator import run_claim
from app.pipeline.errors import PipelineError

REPO_ROOT = Path(__file__).resolve().parents[2]
SYNTHETIC_DIR = REPO_ROOT / "data" / "synthetic-dataset"
EVAL_DIR = REPO_ROOT / "data" / "evaluation"
SAMPLE_DIR = REPO_ROOT / "data" / "sample-claim"

DECISION_MAP = {
    "covered": "COVERED",
    "not_covered": "NOT_COVERED",
    "undetermined": "HUMAN_REVIEW",
    "human_review": "HUMAN_REVIEW",
}
ROUTE_MAP = {
    "automatic": "automatic",
    "human_review": "human_review",
    "fraud_review": "fraud_review",
}


def fraud_bucket(score_100: float) -> str:
    """Buckets de risque : low <30, medium 30-45, high >= seuil de revue."""
    if score_100 < 30:
        return "low"
    if score_100 < settings.fraud_review_threshold:
        return "medium"
    return "high"


def _resolve_path(base: Path, rel: str) -> Path:
    """Résout un chemin d'attachment relatif au fichier de cas."""
    p = (base / rel).resolve()
    return p if p.exists() else (REPO_ROOT / rel).resolve()


def load_cases() -> tuple[list[dict[str, Any]], str]:
    """Construit la liste des cas : officiels + démonstration + étendus."""
    cases: list[dict[str, Any]] = []

    official_expected = {
        c["claim_id"]: c
        for c in json.loads((SYNTHETIC_DIR / "expected-results.json").read_text("utf-8"))
    }
    official_claims = json.loads((SYNTHETIC_DIR / "claims.json").read_text("utf-8"))
    for c in official_claims:
        c["_base_dir"] = str(SYNTHETIC_DIR)
        c["_expected"] = official_expected.get(c["claim_id"], {})
        c["_source"] = "official synthetic-dataset"
        cases.append(c)

    demo = json.loads((SAMPLE_DIR / "claim.json").read_text("utf-8"))
    demo["_base_dir"] = str(SAMPLE_DIR)
    demo["_expected"] = {
        "coverage_decision": "covered",
        "route": "automatic",
        "fraud_risk": "low",
        "required_citations": ["C-01", "C-05"],
        "scenario": "Dossier de démonstration officiel (déclaré cohérent)",
    }
    demo["_source"] = "official sample-claim"
    cases.append(demo)

    extra_file = EVAL_DIR / "cases-extra.json"
    if extra_file.exists():
        extra = json.loads(extra_file.read_text("utf-8"))
        extra_expected = {
            c["claim_id"]: c
            for c in json.loads((EVAL_DIR / "expected-results-extra.json").read_text("utf-8"))["cases"]
        }
        for c in extra["cases"]:
            c["_base_dir"] = str(EVAL_DIR)
            c["_expected"] = extra_expected.get(c["claim_id"], {})
            c["_source"] = "extended evaluation set"
            cases.append(c)
    return cases, f"{len(cases)} cas (4 officiels + 1 démo + {max(0, len(cases) - 5)} étendus)"


def run_single_case(case: dict[str, Any]) -> dict[str, Any]:
    """Exécute un cas et retourne le résultat complet du pipeline."""
    base = Path(case["_base_dir"])
    form = {k: v for k, v in case.items() if not k.startswith("_")}
    if case.get("policy_block"):
        form["policy"] = case["policy_block"]

    documents: list[DocumentInfo] = []
    attachments_detail: list[dict[str, Any]] = []
    for idx, att in enumerate(case.get("attachments", []), start=1):
        # Les attachments peuvent être des strings (synthetic-dataset) ou des
        # dicts {type, path} (sample-claim officiel).
        rel = att["path"] if isinstance(att, dict) else str(att)
        path = _resolve_path(base, rel)
        doc_type = path.suffix.lower().lstrip(".")
        if doc_type == "svg":
            doc_type = "image"
        elif doc_type in ("txt", "md"):
            doc_type = "txt"
        elif doc_type == "json":
            doc_type = "form"
        else:
            doc_type = "pdf"
        doc_id = f"attachment-{idx:02d}"
        exists = path.exists()
        documents.append(DocumentInfo(
            doc_id=doc_id,
            filename=path.name,
            path=path,
            doc_type=doc_type,
            size_bytes=path.stat().st_size if exists else 0,
            status="ok" if exists else "unreadable",
        ))
        attachments_detail.append({"doc_id": doc_id, "path": str(path), "exists": exists})

    started = time.perf_counter()
    result = run_claim(
        claim_id=case["claim_id"],
        form=form,
        form_source="claim.json (évaluation)",
        documents=documents,
    )
    total_ms = (time.perf_counter() - started) * 1000
    result["total_ms"] = round(total_ms, 1)
    result["attachments"] = attachments_detail
    return result


def check_citations(store: dict[str, Any], citations: list[str]) -> list[str]:
    """Retourne les citations invalides pour un store sérialisé."""
    evidence_ids = {e["evidence_id"] for e in store["evidences"]}
    clause_ids: set[str] = set()
    for e in store["evidences"]:
        if e["attributes"].get("clause_id"):
            clause_ids.add(str(e["attributes"]["clause_id"]))
        for cid in e["attributes"].get("clause_ids", []) or []:
            clause_ids.add(str(cid))
    return [c for c in citations if c not in evidence_ids and c not in clause_ids]


def run_evaluation() -> dict[str, Any]:
    """Exécute le protocole complet et écrit les résultats."""
    cases, label = load_cases()
    print(f"Harness d'évaluation : {label}")
    per_case: list[dict[str, Any]] = []
    latencies: list[float] = []
    n_citation_valid = 0
    n_schema_ok = 0
    example_decision_written = False

    for case in cases:
        cid = case["claim_id"]
        expected = case.get("_expected", {})
        try:
            result = run_single_case(case)
        except PipelineError as exc:
            per_case.append({
                "claim_id": cid,
                "scenario": expected.get("scenario", ""),
                "error_state": exc.state.value,
                "message": exc.message,
                "expected": expected,
                "pass": expected.get("coverage_decision") in (None,),
            })
            continue
        except Exception as exc:
            per_case.append({
                "claim_id": cid,
                "scenario": expected.get("scenario", ""),
                "error_state": "unexpected_failure",
                "message": str(exc),
                "trace": traceback.format_exc(limit=2),
                "expected": expected,
                "pass": False,
            })
            continue

        decision = result["decision"]
        store = result["evidence_store"]
        # Contrôle du schéma officiel sur chaque dossier évalué
        try:
            validate_store_dict(store)
            schema_ok = True
        except PipelineError:
            schema_ok = False
        n_schema_ok += int(schema_ok)

        invalid_citations = check_citations(store, decision["citations"])
        n_citation_valid += int(not invalid_citations)
        latencies.append(result["total_ms"])

        exp_decision = DECISION_MAP.get(expected.get("coverage_decision", ""))
        exp_route = ROUTE_MAP.get(expected.get("route", ""))
        exp_risk = expected.get("fraud_risk", "")
        got_bucket = fraud_bucket(decision["fraud_score"])
        missing_citations = [c for c in expected.get("required_citations", [])
                             if c not in decision["citations"]]

        checks = {
            "decision": (decision["decision"] == exp_decision) if exp_decision else None,
            "route": (decision["route"] == exp_route) if exp_route else None,
            "fraud_risk": (got_bucket == exp_risk) if exp_risk not in ("", "unknown") else None,
            "required_citations": (not missing_citations),
            "citations_valid": (not invalid_citations),
            "schema_official": schema_ok,
        }
        passed = all(v is not False for v in checks.values())

        per_case.append({
            "claim_id": cid,
            "source": case.get("_source"),
            "scenario": expected.get("scenario", ""),
            "expected": {k: expected.get(k) for k in
                         ("coverage_decision", "route", "fraud_risk", "required_citations")},
            "observed": {
                "decision": decision["decision"],
                "route": decision["route"],
                "fraud_score": decision["fraud_score"],
                "fraud_risk_bucket": got_bucket,
                "citations": decision["citations"],
                "confidence": decision["confidence"],
                "eligible_amount_eur": decision["eligible_amount_eur"],
                "consistency": store["consistency"]["status"],
            },
            "checks": checks,
            "missing_citations": missing_citations,
            "invalid_citations": invalid_citations,
            "latency_ms": result["total_ms"],
            "timings": result["timings"],
            "pass": passed,
        })

        # results/example-decision.json : format exigé par RESULTS_EXPECTATIONS.md
        if cid == "CLM-SYN-001" and not example_decision_written:
            _write_example_decision(case, decision)
            example_decision_written = True

    latencies_sorted = sorted(latencies)
    n = len(latencies_sorted)
    summary = {
        "n_cases": len(per_case),
        "n_pass": sum(1 for c in per_case if c.get("pass")),
        "decision_accuracy": _rate(per_case, "decision"),
        "routing_accuracy": _rate(per_case, "route"),
        "fraud_risk_accuracy": _rate(per_case, "fraud_risk"),
        "required_citations_rate": _rate(per_case, "required_citations"),
        "citation_validity_rate": round(n_citation_valid / n, 3) if n else 0.0,
        "schema_conformity_rate": round(n_schema_ok / n, 3) if n else 0.0,
        "human_review_rate": (
            sum(1 for c in per_case
                if c.get("observed", {}).get("decision") == "HUMAN_REVIEW") / n
            if n else 0.0
        ),
        "avg_latency_ms": round(sum(latencies) / n, 1) if n else 0.0,
        "p95_latency_ms": round(latencies_sorted[min(n - 1, int(0.95 * n))], 1) if n else 0.0,
    }

    # Matrice de confusion du modèle de fraude sur son split de test réel
    fraud_meta_file = settings.ml_artifacts_dir / "fraud_model_meta.json"
    fraud_model_metrics: dict[str, Any] = {}
    if fraud_meta_file.exists():
        meta = json.loads(fraud_meta_file.read_text("utf-8"))
        fraud_model_metrics = meta.get("test_metrics", {})
        fraud_model_metrics["dataset"] = meta.get("dataset")
        fraud_model_metrics["note"] = meta.get("note")

    # Matrice de confusion décision du système (sur le jeu d'évaluation)
    cm = {"COVERED": {}, "NOT_COVERED": {}, "HUMAN_REVIEW": {}}
    for c in per_case:
        exp = c.get("expected", {}).get("coverage_decision")
        obs = c.get("observed", {}).get("decision")
        if exp and obs:
            key = DECISION_MAP.get(exp, exp)
            cm.setdefault(key, {})
            cm[key][obs] = cm[key].get(obs, 0) + 1

    metrics = {
        "run_at": datetime.now(timezone.utc).isoformat(),
        "protocol": label,
        "summary": summary,
        "system_confusion_matrix": cm,
        "fraud_model_test_metrics": fraud_model_metrics,
        "separations": {
            "note": (
                "Les métriques système (décision/routage) portent sur le jeu "
                "d'évaluation de démonstration ; les métriques du modèle de "
                "fraude portent sur son split de test Kaggle (3 084 dossiers "
                "jamais vus à l'entraînement). Les deux jeux ne doivent pas "
                "être confondus."
            ),
        },
        "cases": per_case,
    }

    _write_results(metrics)
    return metrics


def _rate(per_case: list[dict[str, Any]], check: str) -> float:
    vals = [c.get("checks", {}).get(check) for c in per_case if c.get("checks")]
    meaningful = [v for v in vals if v is not None]
    return round(sum(1 for v in meaningful if v) / len(meaningful), 3) if meaningful else 0.0


def _write_example_decision(case: dict[str, Any], decision: dict[str, Any]) -> None:
    """Écrit results/example-decision.json au format officiel."""
    out = {
        "claim_id": decision["claim_id"],
        "decision": decision["decision"].lower(),
        "route": decision["route"],
        "fraud_score": round(decision["fraud_score"] / 100, 2),
        "fraud_signals": decision["fraud_signals"],
        "eligible_amount_eur": decision["eligible_amount_eur"],
        "citations": decision["citations"],
        "confidence": decision["confidence"],
        "needs_human_review": decision["needs_human_review"],
        "explanation": decision["explanation"],
    }
    settings.results_dir.mkdir(parents=True, exist_ok=True)
    (settings.results_dir / "example-decision.json").write_text(
        json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8"
    )


def _write_results(metrics: dict[str, Any]) -> None:
    settings.results_dir.mkdir(parents=True, exist_ok=True)
    (settings.results_dir / "evaluation-metrics.json").write_text(
        json.dumps(metrics, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    cases = [
        {k: v for k, v in c.items() if k != "trace"}
        for c in metrics["cases"]
    ]
    (settings.results_dir / "synthetic-cases-run.json").write_text(
        json.dumps(cases, indent=2, ensure_ascii=False), encoding="utf-8"
    )


if __name__ == "__main__":
    m = run_evaluation()
    print(json.dumps(m["summary"], indent=2, ensure_ascii=False))
