"""Execute data/sample-claim (format de demonstration de l'organisateur) et compare l'EvidenceStore
obtenu a data/sample-claim/expected-evidence-store.json, fait par fait (les identifiants different :
le kit ne fixe pas de convention de nommage, on compare donc le contenu).

Usage : python -m evaluation.run_sample [--no-dense]
"""
from __future__ import annotations

import argparse
import json

from vericlaim.config import RESULTS_DIR, SAMPLE_CLAIM_DIR, SYNTHETIC_DIR
from vericlaim.orchestrator import ClaimResult, process_claim


def run(use_dense: bool = True) -> ClaimResult:
    raw = json.loads((SAMPLE_CLAIM_DIR / "claim.json").read_text(encoding="utf-8"))
    policies = json.loads((SYNTHETIC_DIR / "policies.json").read_text(encoding="utf-8"))
    return process_claim(raw, policies, SAMPLE_CLAIM_DIR, use_dense=use_dense)


def compare_to_expected(r: ClaimResult) -> list[dict]:
    exp = json.loads((SAMPLE_CLAIM_DIR / "expected-evidence-store.json").read_text(encoding="utf-8"))
    by_ref = {}
    for e in r.store.evidences:
        by_ref.setdefault(e.source_type, []).append(e)
    images = {(e.source_ref or "").split("#")[0].split("/")[-1]: e for e in by_ref.get("image", [])}

    def attr(source, key):
        return next((e.attributes.get(key) for e in by_ref.get(source, []) if key in e.attributes), None)

    checks = []
    for x in exp["evidences"]:
        a = x["attributes"]
        if "incident_date" in a:
            got = attr("form", "incident_date")
        elif "amount_eur" in a and x["source_type"] == "pdf":
            got = attr("pdf", "amount_eur")
        elif x["source_type"] == "image":
            img = images.get(x["source_ref"].split("#")[0])
            got = img.attributes.get("severity") if img else None
            a = {"severity": a["severity"]}
        elif "coverage" in a:
            got = "collision_damage" in (attr("contract", "coverage") or [])
            a = {"coverage": True}
        else:
            continue
        want = next(iter(a.values()))
        checks.append({"expected_id": x["evidence_id"], "expected": want, "got": got, "ok": got == want})
    checks.append({"expected_id": "consistency.status", "expected": exp["consistency"]["status"],
                   "got": r.store.consistency.status, "ok": r.store.consistency.status == exp["consistency"]["status"],
                   "note": "ecart attendu : les dates de la police ne sont pas fournies dans ce dossier"})
    return checks


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-dense", action="store_true")
    args = ap.parse_args(argv)
    r = run(use_dense=not args.no_dense)
    checks = compare_to_expected(r)
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    (RESULTS_DIR / "sample-claim-result.json").write_text(
        json.dumps({**r.to_dict(), "comparison_expected_evidence_store": checks}, indent=2, ensure_ascii=False),
        encoding="utf-8")
    d = r.decision
    print(f"{d.claim_id} : {d.decision} / {d.route} / fraude {d.fraud_risk} ({d.fraud_score:.2f}) / "
          f"montant {d.eligible_amount_eur}")
    print(d.explanation)
    for c in checks:
        print(f"  {'OK ' if c['ok'] else 'ECART'} {c['expected_id']:<32} attendu={c['expected']!s:<12} obtenu={c['got']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
