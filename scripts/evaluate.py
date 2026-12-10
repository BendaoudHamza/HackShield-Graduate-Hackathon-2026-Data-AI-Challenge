"""Evaluation de VeriClaim sur les jeux de dossiers avec resultats attendus.

Usage : python scripts/evaluate.py

Pour chaque split (official-dev et team-holdout) :
- traite chaque dossier avec l'orchestrateur ;
- sauvegarde results/decisions/<id>.json et results/evidence/<id>.json ;
- compare la decision obtenue au resultat attendu.

Produit results/metrics.json, results/RESULTS.md et results/example-decision.json.
"""

import json
import math
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from vericlaim.arbiter import validate_citations  # noqa: E402
from vericlaim.pipeline import process_claim  # noqa: E402

DATA_DIR = ROOT / "data"
RESULTS_DIR = ROOT / "results"
POLICIES_PATH = DATA_DIR / "synthetic-dataset" / "policies.json"

SPLITS = {
    "official-dev": DATA_DIR / "synthetic-dataset",
    "team-holdout": DATA_DIR / "team-holdout",
}

EXAMPLE_CLAIM_ID = "CLM-SYN-001"

# Le prototype n'appelle aucun service payant
COST_PER_CLAIM_EUR = 0.0


def _load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, contenu) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(contenu, ensure_ascii=False, indent=2), encoding="utf-8")


def _pct(numerateur: float, denominateur: float) -> Optional[float]:
    """Pourcentage arrondi, ou None si le denominateur est nul."""
    if denominateur == 0:
        return None
    return round(100 * numerateur / denominateur, 1)


def _ratio(numerateur: float, denominateur: float) -> Optional[float]:
    if denominateur == 0:
        return None
    return round(numerateur / denominateur, 3)


def _p95(valeurs: list[float]) -> float:
    """95e centile par la methode du rang le plus proche."""
    if not valeurs:
        return 0.0
    triees = sorted(valeurs)
    rang = max(1, math.ceil(0.95 * len(triees)))
    return round(triees[rang - 1], 2)


# ---------------------------------------------------------------------------
# Execution des dossiers
# ---------------------------------------------------------------------------

def run_split(split: str, dossier: Path, policies: list) -> list[dict]:
    """Traite tous les dossiers d'un split et retourne le detail par dossier."""
    claims = _load_json(dossier / "claims.json")
    attendus = {r["claim_id"]: r for r in _load_json(dossier / "expected-results.json")}

    details = []
    for claim in claims:
        claim_id = claim.get("claim_id")
        decision, store = process_claim(claim, dossier, policies)

        decision_json = decision.model_dump(mode="json")
        _write_json(RESULTS_DIR / "decisions" / f"{claim_id}.json", decision_json)
        _write_json(RESULTS_DIR / "evidence" / f"{claim_id}.json", store.model_dump(mode="json"))
        if claim_id == EXAMPLE_CLAIM_ID:
            _write_json(RESULTS_DIR / "example-decision.json", decision_json)

        attendu = attendus.get(claim_id, {})
        requises = attendu.get("required_citations", [])
        trouvees = [c for c in requises if c in decision.citations]
        montant_attendu = attendu.get("eligible_amount_eur")

        details.append({
            "split": split,
            "claim_id": claim_id,
            "expected_decision": attendu.get("coverage_decision"),
            "decision": decision.decision,
            "expected_route": attendu.get("route"),
            "route": decision.route,
            "expected_fraud_risk": attendu.get("fraud_risk"),
            "fraud_risk": decision.fraud_risk,
            "fraud_score": decision.fraud_score,
            "expected_eligible_amount_eur": montant_attendu,
            "eligible_amount_eur": decision.eligible_amount_eur,
            "required_citations": requises,
            "required_citations_found": trouvees,
            "citations": decision.citations,
            "invalid_citations": validate_citations(decision, store),
            "errors": decision.errors,
            "latency_ms": decision.latency_ms,
            "decision_ok": decision.decision == attendu.get("coverage_decision"),
            "route_ok": decision.route == attendu.get("route"),
            "fraud_ok": decision.fraud_risk == attendu.get("fraud_risk"),
            "amount_ok": montant_attendu is None or decision.eligible_amount_eur == montant_attendu,
            "note": attendu.get("note", ""),
        })
    return details


# ---------------------------------------------------------------------------
# Metriques
# ---------------------------------------------------------------------------

def compute_metrics(details: list[dict]) -> dict:
    """Calcule les metriques agregees sur une liste de dossiers."""
    n = len(details)

    # Revue : tout ce qui n'est pas traite automatiquement
    revue_attendue = [d["expected_route"] != "automatic" for d in details]
    revue_obtenue = [d["route"] != "automatic" for d in details]
    revue_vp = sum(a and o for a, o in zip(revue_attendue, revue_obtenue))

    # Fraude : classe positive = risque "high"
    tp = sum(d["expected_fraud_risk"] == "high" and d["fraud_risk"] == "high" for d in details)
    fp = sum(d["expected_fraud_risk"] != "high" and d["fraud_risk"] == "high" for d in details)
    fn = sum(d["expected_fraud_risk"] == "high" and d["fraud_risk"] != "high" for d in details)
    tn = n - tp - fp - fn
    precision = _ratio(tp, tp + fp)
    recall = _ratio(tp, tp + fn)
    if precision is None or recall is None or precision + recall == 0:
        f1 = None
    else:
        f1 = round(2 * precision * recall / (precision + recall), 3)

    nb_requises = sum(len(d["required_citations"]) for d in details)
    nb_trouvees = sum(len(d["required_citations_found"]) for d in details)
    latences = [d["latency_ms"] for d in details]

    return {
        "cases": n,
        "decision_accuracy_pct": _pct(sum(d["decision_ok"] for d in details), n),
        "route_accuracy_pct": _pct(sum(d["route_ok"] for d in details), n),
        "fraud_level_accuracy_pct": _pct(sum(d["fraud_ok"] for d in details), n),
        "eligible_amount_accuracy_pct": _pct(
            sum(d["amount_ok"] for d in details if d["expected_eligible_amount_eur"] is not None),
            sum(d["expected_eligible_amount_eur"] is not None for d in details),
        ),
        "human_review_rate_pct": _pct(sum(revue_obtenue), n),
        "review_precision_pct": _pct(revue_vp, sum(revue_obtenue)),
        "review_recall_pct": _pct(revue_vp, sum(revue_attendue)),
        "required_citations_found_pct": _pct(nb_trouvees, nb_requises),
        "decisions_with_invalid_citation_pct": _pct(sum(bool(d["invalid_citations"]) for d in details), n),
        "fraud_confusion_matrix": {"tp": tp, "fp": fp, "fn": fn, "tn": tn},
        "fraud_precision": precision,
        "fraud_recall": recall,
        "fraud_f1": f1,
        "latency_mean_ms": round(sum(latences) / n, 2) if n else 0.0,
        "latency_p95_ms": _p95(latences),
        "cost_per_claim_eur": COST_PER_CLAIM_EUR,
    }


# ---------------------------------------------------------------------------
# Rapport
# ---------------------------------------------------------------------------

METRIC_LABELS = [
    ("decision_accuracy_pct", "Exactitude de la decision (%)"),
    ("route_accuracy_pct", "Exactitude de la route (%)"),
    ("fraud_level_accuracy_pct", "Exactitude du niveau de fraude (%)"),
    ("eligible_amount_accuracy_pct", "Exactitude du montant eligible (%)"),
    ("human_review_rate_pct", "Taux de revue humaine (%)"),
    ("review_precision_pct", "Precision de la mise en revue (%)"),
    ("review_recall_pct", "Rappel de la mise en revue (%)"),
    ("required_citations_found_pct", "Citations requises retrouvees (%)"),
    ("decisions_with_invalid_citation_pct", "Decisions avec citation invalide (%)"),
    ("fraud_precision", "Precision fraude (high)"),
    ("fraud_recall", "Rappel fraude (high)"),
    ("fraud_f1", "F1 fraude (high)"),
    ("latency_mean_ms", "Latence moyenne (ms)"),
    ("latency_p95_ms", "Latence p95 (ms)"),
    ("cost_per_claim_eur", "Cout par dossier (EUR)"),
]


def _fmt(valeur) -> str:
    if valeur is None:
        return "n/a"
    if isinstance(valeur, float):
        return f"{valeur:g}"
    return str(valeur)


def _compare(attendu, obtenu, ok: bool) -> str:
    """Cellule "attendu -> obtenu", marquee si different."""
    if ok:
        return _fmt(obtenu)
    return f"**{_fmt(attendu)} -> {_fmt(obtenu)}**"


def build_report(metrics: dict) -> str:
    """Construit results/RESULTS.md."""
    noms = list(metrics["splits"]) + ["overall"]
    blocs = {**metrics["splits"], "overall": metrics["overall"]}

    lignes = [
        "# Resultats de l'evaluation VeriClaim",
        "",
        f"Genere le {metrics['generated_at']} par `python scripts/evaluate.py`.",
        "",
        "## Metriques",
        "",
        "| Metrique | " + " | ".join(noms) + " |",
        "|---|" + "---|" * len(noms),
    ]
    for cle, libelle in METRIC_LABELS:
        lignes.append(f"| {libelle} | " + " | ".join(_fmt(blocs[n][cle]) for n in noms) + " |")
    lignes.append("| Dossiers | " + " | ".join(str(blocs[n]["cases"]) for n in noms) + " |")

    lignes += [
        "",
        "## Matrice de confusion fraude (positif = high)",
        "",
        "| Split | VP | FP | FN | VN |",
        "|---|---|---|---|---|",
    ]
    for n in noms:
        m = blocs[n]["fraud_confusion_matrix"]
        lignes.append(f"| {n} | {m['tp']} | {m['fp']} | {m['fn']} | {m['tn']} |")

    lignes += [
        "",
        "## Detail par dossier",
        "",
        "Une cellule en gras indique un ecart : `attendu -> obtenu`.",
        "",
        "| Split | Dossier | Decision | Route | Fraude | Montant eligible | Citations requises | Citation invalide |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for d in metrics["cases"]:
        requises = d["required_citations"]
        manquantes = [c for c in requises if c not in d["required_citations_found"]]
        if not requises:
            citations = "-"
        elif manquantes:
            citations = f"**manque {', '.join(manquantes)}**"
        else:
            citations = ", ".join(requises)
        montant = "-" if d["expected_eligible_amount_eur"] is None and d["eligible_amount_eur"] is None \
            else _compare(d["expected_eligible_amount_eur"], d["eligible_amount_eur"], d["amount_ok"])
        lignes.append(
            f"| {d['split']} | {d['claim_id']} "
            f"| {_compare(d['expected_decision'], d['decision'], d['decision_ok'])} "
            f"| {_compare(d['expected_route'], d['route'], d['route_ok'])} "
            f"| {_compare(d['expected_fraud_risk'], d['fraud_risk'], d['fraud_ok'])} "
            f"| {montant} | {citations} "
            f"| {', '.join(d['invalid_citations']) or 'non'} |"
        )

    lignes += ["", "## Notes des dossiers", ""]
    for d in metrics["cases"]:
        if d["note"]:
            lignes.append(f"- **{d['claim_id']}** : {d['note']}")
    return "\n".join(lignes) + "\n"


def print_summary(metrics: dict) -> None:
    """Affiche un resume dans le terminal."""
    blocs = {**metrics["splits"], "overall": metrics["overall"]}
    for nom, m in blocs.items():
        print(
            f"[{nom}] {m['cases']} dossiers | decision {_fmt(m['decision_accuracy_pct'])}% "
            f"| route {_fmt(m['route_accuracy_pct'])}% | fraude {_fmt(m['fraud_level_accuracy_pct'])}% "
            f"| citations requises {_fmt(m['required_citations_found_pct'])}% "
            f"| citations invalides {_fmt(m['decisions_with_invalid_citation_pct'])}% "
            f"| latence moy. {_fmt(m['latency_mean_ms'])} ms"
        )
    ecarts = [d for d in metrics["cases"]
              if not (d["decision_ok"] and d["route_ok"] and d["fraud_ok"] and d["amount_ok"])]
    if ecarts:
        print("Ecarts :")
        for d in ecarts:
            print(
                f"  {d['claim_id']} : decision {d['expected_decision']}/{d['decision']}, "
                f"route {d['expected_route']}/{d['route']}, "
                f"fraude {d['expected_fraud_risk']}/{d['fraud_risk']} (attendu/obtenu)"
            )
    print(f"Rapport : {RESULTS_DIR / 'RESULTS.md'}")


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    policies = _load_json(POLICIES_PATH)
    tous = []
    par_split = {}
    for split, dossier in SPLITS.items():
        details = run_split(split, dossier, policies)
        par_split[split] = compute_metrics(details)
        tous += details

    metrics = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
        "splits": par_split,
        "overall": compute_metrics(tous),
        "cases": tous,
    }
    _write_json(RESULTS_DIR / "metrics.json", metrics)
    (RESULTS_DIR / "RESULTS.md").write_text(build_report(metrics), encoding="utf-8")
    print_summary(metrics)


if __name__ == "__main__":
    main()
