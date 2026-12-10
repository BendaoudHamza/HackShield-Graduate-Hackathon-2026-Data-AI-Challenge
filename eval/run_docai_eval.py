"""Measure the document-AI extraction field by field and run end-to-end verification scenarios.

  python eval/build_docai_fixtures.py path/to/constat_vierge.png
  python eval/run_docai_eval.py            # needs the local NuExtract3 server (scripts/start_nuextract)

Writes results/eval/docai_metrics.json and results/eval/DOCAI_REPORT.md.
Ground truth: eval/fixtures/docai/labels.json (synthetic documents only).
"""
from __future__ import annotations

import json
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from vericlaim.extractors import Extractors, norm_plate  # noqa: E402

FIX = ROOT / "eval" / "fixtures" / "docai"
OUT = ROOT / "results" / "eval"


def same(field, got, truth):
    if got is None:
        return False
    if field.startswith("immatriculation") or field.startswith("numero_police"):
        return norm_plate(got) == norm_plate(truth)
    if isinstance(truth, (int, float)):
        try:
            return abs(float(got) - float(truth)) <= 1
        except (TypeError, ValueError):
            return False
    if isinstance(truth, list):
        return sorted(got or []) == sorted(truth)
    g, t = str(got).lower().strip(), str(truth).lower().strip()
    return g == t or (len(t) > 6 and (t in g or g in t))


def main():
    labels = json.loads((FIX / "labels.json").read_text("utf-8"))
    ex = Extractors()
    st = ex.status()
    if not st["nuextract3"]["available"] and not any((ROOT / "var" / "docai-cache").glob("nx-*.json")):
        print("NuExtract3 server not running:", st["nuextract3"]["detail"])
        sys.exit(1)
    docs, totals = [], {"fields": 0, "correct": 0}
    for fname, truth in labels.items():
        t0 = time.perf_counter()
        x = ex.constat(FIX / fname) if fname.startswith("constat") else ex.devis(FIX / fname)
        dt = round(time.perf_counter() - t0, 1)
        rows = []
        for k, tv in truth.items():
            if k == "lines":
                got = [(li.get("designation"), li.get("montant")) for li in x.line_items]
                amounts_ok = sum(any(abs((g[1] or 0) - l["montant"]) <= 1 for g in got) for l in tv)
                rows.append({"field": "line_amounts", "truth": len(tv), "got": len(got), "ok": amounts_ok == len(tv),
                             "detail": f"{amounts_ok}/{len(tv)} montants retrouves"})
                continue
            key = {"immatriculation": "vehicule_immatriculation"}.get(k, k) if fname.startswith("devis") else k
            got = x.get(key)
            if k.startswith("degats_apparents"):  # the damage text may land in either damage field of the form
                side = k[-1]
                got = x.get(k) or x.get(f"point_de_choc_{side}")
            rows.append({"field": k, "truth": tv, "got": got, "ok": same(k, got, tv)})
        ok = sum(r["ok"] for r in rows)
        totals["fields"] += len(rows)
        totals["correct"] += ok
        docs.append({"file": fname, "backend": x.backend, "seconds": x.latency_s or dt, "cached": dt < 2, "accuracy": f"{ok}/{len(rows)}",
                     "rows": rows})
        print(fname, x.backend, f"{ok}/{len(rows)}", f"{dt}s", flush=True)

    # end-to-end scenarios (re-use the cached extractions)
    from vericlaim.pipeline import Pipeline
    pipe = Pipeline()
    photo = ROOT / "eval" / "fixtures" / "docai" / "photo_front.jpg"
    base = {"policy_id": "POL-SYN-AUTO-001", "incident": {"date": "2026-08-02", "type": "collision",
                                                          "description": "Choc avant avec un autre vehicule"},
            "estimated_amount_eur": 5760, "currency": "MAD", "third_party": True,
            "human_fields": {"vehicle_plate": "12345-A-6", "vehicle_model": "Toyota Corolla",
                             "damaged_area": "pare-choc avant", "insured_vehicle": None}}
    scen = {
        "coherent": ["constat_synth_ma.png", "devis_synth_front.png"],
        "estimate_rear_and_before_accident": ["constat_synth_ma.png", "devis_synth_rear.png"],
        "constat_missing": ["devis_synth_front.png"],
    }
    expected = {"coherent": {"VERIFIED", "NEEDS_REVIEW"}, "estimate_rear_and_before_accident": {"HIGH_RISK"},
                "constat_missing": {"INCOMPLETE"}}
    e2e = []
    for name, files in scen.items():
        atts = [{"path": str(FIX / f), "type": "document", "role": "constat" if f.startswith("constat") else "repair_estimate"}
                for f in files]
        if photo.exists():
            atts.append({"path": str(photo), "type": "image"})
        claim = {**json.loads(json.dumps(base)), "claim_id": f"DOCAI-{name.upper()}", "attachments": atts}
        r = pipe.run(claim, ROOT)
        v = r["verification"]
        e2e.append({"scenario": name, "status": v["status"], "score": v["score"], "expected": sorted(expected[name]),
                    "ok": v["status"] in expected[name], "route": r["decision"]["route"],
                    "findings": [f"{f['severity']}:{f['rule']} {f['title']}" for f in v["findings"]],
                    "franchise": v["franchise"]["state"], "bareme": (v.get("bareme") or {}).get("cid_case")})
        print(name, v["status"], v["score"], r["decision"]["route"], flush=True)
    m = {"generated_at": datetime.now().isoformat(timespec="seconds"), "hardware": "2 vCPU, 8 GB RAM, no GPU",
         "field_accuracy": f"{totals['correct']}/{totals['fields']}", "documents": docs, "end_to_end": e2e}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "docai_metrics.json").write_text(json.dumps(m, indent=2, ensure_ascii=False, default=str), "utf-8")
    L = ["# Evaluation IA documentaire (NuExtract3 local)", "", f"Genere le {m['generated_at']} - materiel : {m['hardware']}.",
         "", f"**Exactitude des champs : {m['field_accuracy']}** (documents synthetiques, voir labels.json)", ""]
    for d in docs:
        L += [f"## {d['file']} - {d['backend']} - {d['accuracy']} - {d['seconds']} s", "", "| champ | attendu | extrait | ok |",
              "|---|---|---|---|"]
        L += [f"| {r['field']} | {r['truth']} | {r.get('detail') or r['got']} | {'OK' if r['ok'] else '**NON**'} |" for r in d["rows"]]
        L.append("")
    L += ["## Scenarios de bout en bout", "", "| scenario | statut | attendu | score | route | constats |", "|---|---|---|---|---|---|"]
    for e in e2e:
        L.append(f"| {e['scenario']} | {e['status']} | {', '.join(e['expected'])} | {e['score']} | {e['route']} | "
                 f"{'<br>'.join(e['findings'][:6])} |")
    (OUT / "DOCAI_REPORT.md").write_text("\n".join(L) + "\n", "utf-8")
    print("field accuracy", m["field_accuracy"])


if __name__ == "__main__":
    main()
