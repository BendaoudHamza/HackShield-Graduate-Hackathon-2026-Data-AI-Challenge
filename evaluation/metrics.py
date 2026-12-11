"""Metriques (RESULTS_EXPECTATIONS.md) -> results/metrics.json

Usage : python -m evaluation.metrics [--no-dense] [--repeat 5]

- Decision et routage : exactitude sur les 4 cas, precision du routage automatique,
  rappel de la revue humaine, taux d'abstention, taux de decisions sans citation valide.
- Robustesse : 11 perturbations appliquees aux 4 cas (pieces, dates, montants, injection, photos, detecteur).
- Citations : existence dans l'EvidenceStore, clauses attendues citees, sorties regenerees
  (avec un arbitre volontairement defaillant qui invente une citation).
- Fraude : precision / rappel / F1 et matrice de confusion (positif = revue fraude),
  distribution des scores et seuil ; + metriques du modele appris si results/fraud/metrics.json existe.
- Exploitation : latence moyenne et p95 par dossier, latence et taux d'echec par agent, cout.
- Vision : reprend results/vision/test_metrics.json (split test VehiDE, jamais vu a l'entrainement).
"""
from __future__ import annotations

import argparse
import json
import math
import statistics
import tempfile
from collections import defaultdict
from pathlib import Path

from evaluation.perturbations import build_perturbations, check
from evaluation import run_holdout, run_sample
from evaluation.run_synthetic import compare, load_synthetic
from vericlaim.agents import arbiter as arbiter_mod
from vericlaim.agents.contract_agent import clause_ids, get_retriever
from vericlaim.config import FRAUD_REVIEW_THRESHOLD, RESULTS_DIR, SYNTHETIC_DIR
from vericlaim.orchestrator import process_claim
from vericlaim.validators.citations import decide_with_validation, validate_citations


def p95(values: list[float]) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    return s[max(0, math.ceil(0.95 * len(s)) - 1)]   # methode du rang le plus proche


def prf(tp: int, fp: int, fn: int) -> dict:
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * p * r / (p + r) if p + r else 0.0
    return {"precision": round(p, 3), "recall": round(r, 3), "f1": round(f1, 3)}


def _read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def compute(use_dense: bool = True, repeat: int = 5) -> dict:
    claims, policies, expected = load_synthetic()
    cids = clause_ids()
    # Chargement du modele dense une seule fois AVANT de chronometrer (cout de demarrage, pas par dossier).
    get_retriever(use_dense=use_dense)

    # --- 4 cas synthetiques (repetes pour mesurer la latence) -----------------------
    runs = [[process_claim(c, policies, SYNTHETIC_DIR, use_dense=use_dense) for c in claims] for _ in range(repeat)]
    results = runs[-1]
    latencies = [r.total_latency_ms for run in runs for r in run]
    agent_lat, agent_fail = defaultdict(list), defaultdict(lambda: [0, 0])
    for run in runs:
        for r in run:
            for s in r.steps:
                key = s.name.split(":")[0]
                agent_lat[key].append(s.latency_ms)
                agent_fail[key][1] += 1
                if s.status in ("extraction_failed", "failed", "low_quality", "invalid_input"):
                    agent_fail[key][0] += 1

    reports = [compare(r.decision.model_dump(mode="json"), expected[r.claim_id]) for r in results]
    n = len(reports)
    exp_auto = {r["claim_id"] for r in reports if r["expected"]["route"] == "automatic"}
    got_auto = {r.claim_id for r in results if r.decision.route == "automatic"}
    exp_review = {r["claim_id"] for r in reports if r["expected"]["route"] != "automatic"}
    got_review = {r.claim_id for r in results if r.decision.route != "automatic"}

    # --- Perturbations ---------------------------------------------------------------
    pert_rows = []
    pert_steps = defaultdict(lambda: [0, 0])
    with tempfile.TemporaryDirectory() as tmp:
        for p in build_perturbations(claims, SYNTHETIC_DIR, Path(tmp)):
            r = process_claim(p.claim, policies, p.base_dir, use_dense=use_dense, image_detector=p.detector)
            for st in r.steps:
                key = st.name.split(":")[0]
                pert_steps[key][1] += 1
                if st.status in ("extraction_failed", "failed", "low_quality", "invalid_input"):
                    pert_steps[key][0] += 1
            d = r.decision.model_dump(mode="json")
            pert_rows.append({"name": p.name, "base": p.base_claim_id, "pass": check(d, p.expect, p.degraded),
                              "expected": p.expect, "decision": d["decision"], "route": d["route"],
                              "fraud_risk": d["fraud_risk"], "errors": d["errors"],
                              "invalid_citations": validate_citations(r.decision, r.store, cids)})

    # --- Citations : arbitre defaillant -> rejet + regeneration ------------------------
    def faulty(store, rejected=None):
        d = arbiter_mod.decide(store, rejected=rejected)
        return d if rejected else d.model_copy(update={"citations": d.citations + ["ev-invented"]})

    regenerated, faulty_ok = 0, 0
    for r in results:
        dec, journal = decide_with_validation(r.store, cids, faulty)
        regenerated += sum(1 for j in journal if j["status"] == "citation_invalid")
        faulty_ok += int(dec == r.decision)

    holdout = run_holdout.run(use_dense=use_dense)
    sample_res = run_sample.run(use_dense=use_dense)
    sample = {"decision": sample_res.decision.model_dump(mode="json"),
              "comparaison_expected_evidence_store": run_sample.compare_to_expected(sample_res)}

    all_decisions = [r.decision for r in results]
    cited = [(c, r) for r in results for c in r.decision.citations]
    invalid_final = sum(1 for r in results if validate_citations(r.decision, r.store, cids))
    invalid_final += sum(1 for p in pert_rows if p["invalid_citations"])

    # --- Fraude (positif = revue fraude attendue) ----------------------------------------
    tp = sum(1 for r in reports if r["expected"]["route"] == "fraud_review" and r["got"]["route"] == "fraud_review")
    fp = sum(1 for r in reports if r["expected"]["route"] != "fraud_review" and r["got"]["route"] == "fraud_review")
    fn = sum(1 for r in reports if r["expected"]["route"] == "fraud_review" and r["got"]["route"] != "fraud_review")
    tn = n - tp - fp - fn

    return {
        "jeu": "4 cas de l'organisateur + perturbations sur les 4 cas + jeu de test cache (12 cas) + data/sample-claim",
        "contract_retrieval_mode": results[0].contract_trace and next(iter(results[0].contract_trace.values()))["mode"],
        "decision_routage": {
            "exactitude_decision": round(sum(r["checks"]["decision"] for r in reports) / n, 3),
            "exactitude_route": round(sum(r["checks"]["route"] for r in reports) / n, 3),
            "exactitude_risque_fraude": round(sum(r["checks"]["fraud_risk"] for r in reports) / n, 3),
            "cas_conformes": f"{sum(r['pass'] for r in reports)}/{n}",
            "precision_routage_automatique": round(len(exp_auto & got_auto) / len(got_auto), 3) if got_auto else None,
            "rappel_revue_humaine": round(len(exp_review & got_review) / len(exp_review), 3) if exp_review else None,
            "taux_abstention_revue": round(sum(d.needs_human_review for d in all_decisions) / n, 3),
            "taux_decisions_sans_citation_valide": round(invalid_final / (n + len(pert_rows)), 3),
            "par_cas": reports,
        },
        "robustesse_perturbations": {
            "taux_reussite": round(sum(p["pass"] for p in pert_rows) / len(pert_rows), 3),
            "n": len(pert_rows),
            "erreurs_par_etape": {k: {"pannes_detectees": f, "executions": t} for k, (f, t) in pert_steps.items()},
            "cas": pert_rows,
        },
        "jeu_test_cache": holdout,
        "sample_claim_organisateur": sample,
        "citations": {
            "taux_citations_existantes": round(
                sum(1 for c, r in cited if not validate_citations(r.decision.model_copy(update={"citations": [c]}),
                                                                 r.store, cids)) / len(cited), 3),
            "clauses_attendues_citees": round(sum(r["checks"]["citations"] for r in reports) / n, 3),
            "erreurs_schema": sum(1 for r in results for s in r.steps if s.name == "schema" and s.status != "ok"),
            "test_arbitre_defaillant": {"citations_inventees_rejetees": regenerated,
                                        "decisions_identiques_apres_regeneration": f"{faulty_ok}/{n}"},
        },
        "fraude_regles": {
            "seuil_revue": FRAUD_REVIEW_THRESHOLD,
            **prf(tp, fp, fn),
            "matrice_confusion": {"vrai_positif": tp, "faux_positif": fp, "faux_negatif": fn, "vrai_negatif": tn},
            "scores": {r.claim_id: r.decision.fraud_score for r in results},
            "remarque": "4 cas seulement : metriques indicatives, pas statistiquement significatives.",
        },
        "fraude_modele_appris": _read_json(RESULTS_DIR / "fraud" / "metrics.json"),
        "vision_test_vehide": (_read_json(RESULTS_DIR / "vision" / "test_metrics.json") or {}).get("global"),
        "vision_chaine": _read_json(RESULTS_DIR / "vision" / "eval_pipeline.json"),
        "exploitation": {
            "repetitions": repeat,
            "latence_moyenne_ms": round(statistics.mean(latencies), 1),
            "latence_p95_ms": round(p95(latencies), 1),
            "latence_moyenne_par_agent_ms": {k: round(statistics.mean(v), 2) for k, v in agent_lat.items()},
            "taux_echec_par_agent": {k: round(f / t, 3) for k, (f, t) in agent_fail.items()},
            "cout_estime_par_dossier_eur": 0.0,
            "cout_remarque": "Execution locale sur CPU, aucun appel a une API payante.",
        },
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-dense", action="store_true")
    ap.add_argument("--repeat", type=int, default=5)
    args = ap.parse_args(argv)
    m = compute(use_dense=not args.no_dense, repeat=args.repeat)
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    (RESULTS_DIR / "metrics.json").write_text(json.dumps(m, indent=2, ensure_ascii=False), encoding="utf-8")
    dr = m["decision_routage"]
    print(f"Cas conformes : {dr['cas_conformes']} | perturbations : {m['robustesse_perturbations']['taux_reussite']:.0%}"
          f" | citations invalides : {dr['taux_decisions_sans_citation_valide']:.0%}"
          f" | latence moyenne {m['exploitation']['latence_moyenne_ms']} ms (p95 {m['exploitation']['latence_p95_ms']} ms)")
    print(f"Jeu de test cache : {m['jeu_test_cache']['cas_conformes']} | automatique a tort : "
          f"{m['jeu_test_cache']['automatique_a_tort'] or 'aucun'}")
    print(f"Ecrit : {RESULTS_DIR / 'metrics.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
