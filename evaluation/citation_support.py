"""Taux de citations qui soutiennent effectivement la conclusion (RESULTS_EXPECTATIONS.md).

Rejoue les dossiers des trois jeux (4 cas de l'organisateur, jeu cache de 12, jeu genere graine 2027)
et applique vericlaim.validators.support.check_support a chaque citation de chaque decision.

Usage : python -m evaluation.citation_support [--no-dense]
Sortie : results/citation_support.json
"""
from __future__ import annotations

import argparse
import json
import tempfile
from pathlib import Path

from vericlaim.config import RESULTS_DIR, SYNTHETIC_DIR
from vericlaim.orchestrator import process_claim
from vericlaim.validators.support import check_support

ROOT = Path(__file__).resolve().parents[1]
HOLDOUT_DIR = ROOT / "data" / "holdout-dataset"
GENERATED_SEED = 2027


def _run_set(name: str, claims: list[dict], policies: list[dict], base_of, use_dense: bool) -> dict:
    rows = []
    for c in claims:
        r = process_claim(c, policies, base_of(c), use_dense=use_dense)
        sup = check_support(r.decision, r.store.evidences)
        rows.append({"claim_id": r.claim_id, "decision": r.decision.decision, "route": r.decision.route,
                     "citations": len(sup), "soutiennent": sum(x["soutient"] for x in sup),
                     "contredisent": sum(x["statut"] == "contredit" for x in sup),
                     "non_soutenues": [x for x in sup if not x["soutient"]]})
    n = sum(r["citations"] for r in rows)
    k = sum(r["soutiennent"] for r in rows)
    return {"jeu": name, "dossiers": len(rows), "citations": n, "soutiennent": k,
            "contredisent": sum(r["contredisent"] for r in rows),
            "taux": round(k / n, 4) if n else None,
            "decisions_entierement_soutenues": sum(r["citations"] == r["soutiennent"] for r in rows),
            "dossiers_detail": rows}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-dense", action="store_true")
    args = ap.parse_args(argv)
    dense = not args.no_dense
    sets = []

    pol = json.loads((SYNTHETIC_DIR / "policies.json").read_text(encoding="utf-8"))
    cl = json.loads((SYNTHETIC_DIR / "claims.json").read_text(encoding="utf-8"))
    sets.append(_run_set("4 cas de l'organisateur", cl, pol, lambda c: SYNTHETIC_DIR, dense))

    if (HOLDOUT_DIR / "claims.json").exists():
        pol = json.loads((HOLDOUT_DIR / "policies.json").read_text(encoding="utf-8"))
        cl = json.loads((HOLDOUT_DIR / "claims.json").read_text(encoding="utf-8"))
        sets.append(_run_set("jeu caché (12)", cl, pol, lambda c: HOLDOUT_DIR, dense))

    from evaluation.heldout import generate
    with tempfile.TemporaryDirectory(prefix="vericlaim-support-") as tmp:
        work = Path(tmp)
        cl, pol, _ = generate(work, GENERATED_SEED)
        sets.append(_run_set(f"jeu généré (graine {GENERATED_SEED})", cl, pol, lambda c: work / c["claim_id"], dense))

    n = sum(s["citations"] for s in sets)
    k = sum(s["soutiennent"] for s in sets)
    out = {"methode": "regles deterministes (vericlaim/validators/support.py) : fonction de chaque clause et "
                      "attributs de chaque preuve compares a la decision",
           "citations": n, "soutiennent": k, "taux": round(k / n, 4) if n else None,
           "contexte": n - k - sum(s["contredisent"] for s in sets),
           "contredisent": sum(s["contredisent"] for s in sets),
           "dossiers": sum(s["dossiers"] for s in sets),
           "decisions_entierement_soutenues": sum(s["decisions_entierement_soutenues"] for s in sets),
           "jeux": sets}
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    path = RESULTS_DIR / "citation_support.json"
    path.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Citations qui soutiennent la conclusion : {k}/{n} ({100 * k / n:.1f} %) sur {out['dossiers']} dossiers ; "
          f"contexte {out['contexte']} ; contredisent {out['contredisent']}")
    for s in sets:
        bad = [(r["claim_id"], x["citation"], x["statut"], x["motif"]) for r in s["dossiers_detail"] for x in r["non_soutenues"]]
        print(f"  {s['jeu']} : {s['soutiennent']}/{s['citations']}" + (f" ; non soutenues : {bad}" if bad else ""))
    print(f"Ecrit : {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
