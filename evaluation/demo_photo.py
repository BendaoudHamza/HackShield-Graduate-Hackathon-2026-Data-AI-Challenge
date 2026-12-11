"""Demo : un dossier complet avec une VRAIE photo (ex. une image du split test VehiDE).

Reprend le dossier CLM-SYN-001 (collision, devis 1850 EUR) en remplacant le dessin SVG par la photo
donnee, puis execute toute la chaine (qualite + YOLOv8n-seg, devis, contrat, fraude, arbitre aveugle).

Usage : python -m evaluation.demo_photo chemin/vers/photo.jpg [--claim-id CLM-DEMO-PHOTO]
Sortie : results/demo-photo-decision.json (la photo elle-meme n'est jamais copiee dans le depot).
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from vericlaim.config import RESULTS_DIR, SYNTHETIC_DIR
from vericlaim.orchestrator import process_claim


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("photo", type=Path)
    ap.add_argument("--claim-id", default="CLM-DEMO-PHOTO")
    ap.add_argument("--no-dense", action="store_true")
    args = ap.parse_args(argv)
    claims = json.loads((SYNTHETIC_DIR / "claims.json").read_text(encoding="utf-8"))
    policies = json.loads((SYNTHETIC_DIR / "policies.json").read_text(encoding="utf-8"))
    claim = json.loads(json.dumps(claims[0]))
    claim["claim_id"] = args.claim_id
    claim["attachments"] = [str(args.photo.resolve())] + [a for a in claim["attachments"] if not a.endswith(".svg")]
    r = process_claim(claim, policies, SYNTHETIC_DIR, use_dense=not args.no_dense)
    d = r.decision
    print(f"{d.claim_id} : {d.decision} / {d.route} / fraude {d.fraud_risk} ({d.fraud_score:.2f})")
    print(d.explanation)
    print("Preuves image :")
    for e in r.store.evidences:
        if e.source_type == "image":
            print(f"  {e.evidence_id} ({e.confidence:.2f}) : {e.claim}")
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    out = RESULTS_DIR / "demo-photo-decision.json"
    out.write_text(json.dumps(r.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Ecrit : {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
