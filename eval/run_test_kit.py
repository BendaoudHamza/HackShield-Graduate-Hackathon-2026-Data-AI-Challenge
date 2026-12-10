"""End-to-end run of the two web test dossiers (test_kit/), exactly as the web form builds them.

  python eval/run_test_kit.py            # real local models
  python eval/run_test_kit.py --fast     # fake document classifier (no XLM-R download needed)

Expected: 1_dossier_correct -> VERIFIED (score >= 80), 2_dossier_faux -> HIGH_RISK.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

KIT = ROOT / "test_kit"
DOSSIERS = {
    "1_dossier_correct": {"amount": 4080, "requested": 3780, "quotation_date": "2026-08-05", "expect": "VERIFIED"},
    "2_dossier_faux": {"amount": 7000, "requested": 5940, "quotation_date": "2026-07-28", "expect": "HIGH_RISK"},
}


def claim_for(name: str, spec: dict) -> dict:
    d = KIT / name
    atts = [{"path": str(d / "photo_avant.jpg"), "type": "image", "view": None},
            {"path": str(d / "devis.pdf"), "type": "document", "role": "repair_estimate"},
            {"path": str(d / "constat.png"), "type": "document", "role": "constat"},
            {"path": str(d / "contrat.txt"), "type": "document", "role": "contract"},
            {"path": str(d / "carte_grise.png"), "type": "document", "role": "registration"},
            {"path": str(d / "declaration_audio.txt"), "type": "audio_transcript"}]
    return {"claim_id": f"KIT-{name[:1]}", "policy_id": "POL-SYN-AUTO-001",
            "incident": {"date": "2026-08-02", "type": "collision",
                         "description": "Choc avant contre le vehicule B qui n'a pas respecte la priorite, "
                                        "Avenue Hassan II, Rabat."},
            "estimated_amount_eur": spec["amount"], "currency": "EUR", "attachments": atts, "reported_by": "web",
            "third_party": True,
            "human_fields": {"vehicle_model": "Toyota Corolla", "damaged_area": "pare-choc avant, calandre, phare avant gauche",
                             "quotation_date": spec["quotation_date"], "vehicle_plate": "12345-A-6",
                             "insured_vehicle": "A", "requested_reimbursement": spec["requested"]}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fast", action="store_true", help="fake document classifier")
    a = ap.parse_args()
    from vericlaim.pipeline import Pipeline

    kw = {}
    if a.fast:
        sys.path.insert(0, str(ROOT / "tests"))
        from conftest import FakeClassifier
        kw["classifier"] = FakeClassifier()
    p = Pipeline(**kw)
    ok = True
    for name, spec in DOSSIERS.items():
        t = time.perf_counter()
        r = p.run(claim_for(name, spec), KIT / name)
        v, d = r.get("verification") or {}, r["decision"]
        good = v.get("status") == spec["expect"]
        ok &= good
        print(f"\n== {name}: {v.get('status')} {v.get('score')}/100 (attendu {spec['expect']}) "
              f"{'OK' if good else 'ECART'} - route {d['route']} / {d['decision']} - fraude {d.get('fraud_score')} "
              f"- {time.perf_counter() - t:.1f} s")
        c = (v.get("extractions") or {}).get("constat") or {}
        print(f"   constat lu par {c.get('backend')} : " + json.dumps(
            {k: f["value"] for k, f in (c.get("fields") or {}).items() if not k.startswith("_") and f["value"]},
            ensure_ascii=False))
        for a in (r.get("stages", {}).get("specialists", {}).get("audio") or []):
            print(f"   audio {a.get('file')} : {a.get('status')} dates={a.get('dates_mentioned')} cotes={a.get('sides_mentioned')}")
        for f in (r.get("evidence_store") or {}).get("findings", []):
            if f["code"].startswith("audio_"):
                print(f"   [audio] {f['code']} : {f['message']}")
        for f in v.get("findings", []):
            print(f"   [{f['severity']}] {f['rule']} {f['title']}")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
