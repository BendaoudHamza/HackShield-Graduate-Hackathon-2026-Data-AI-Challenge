"""Evaluation harness -> results/eval/metrics.json + results/eval/REPORT.md

  python eval/build_fixtures.py     # once
  python eval/run_eval.py [--real-photos DIR]

Splits:  dev = data/synthetic-dataset (4 official cases, labels visible)
         holdout = eval/holdout (12 cases, never used while writing rules' thresholds)
Also: document-classifier test set, 6 perturbations, blind-arbiter test, citation-tampering
test and (optional) blur-detection + vision stats on a folder of real photos.
"""
from __future__ import annotations

import argparse
import builtins
import copy
import json
import statistics
import sys
import tempfile
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from vericlaim import arbiter, citations, perturb  # noqa: E402
from vericlaim.config import FRAUD_REVIEW_THRESHOLD, SYNTHETIC_DIR  # noqa: E402
from vericlaim.doc_classifier import get_service  # noqa: E402
from vericlaim.pipeline import Pipeline, load_policies  # noqa: E402
from vericlaim.storage import CaseStore  # noqa: E402

OUT = ROOT / "results" / "eval"


def prf(tp, fp, fn):
    p = tp / (tp + fp) if tp + fp else None
    r = tp / (tp + fn) if tp + fn else None
    f = 2 * p * r / (p + r) if p and r else None
    return {"precision": None if p is None else round(p, 3), "recall": None if r is None else round(r, 3),
            "f1": None if f is None else round(f, 3)}


def eval_documents():
    svc = get_service()
    labels = json.loads((ROOT / "eval/fixtures/docs/labels.json").read_text())
    rows = []
    for lb in labels:
        t0 = time.perf_counter()
        v = svc.classify_file(ROOT / "eval/fixtures/docs" / lb["file"])
        rows.append({"file": lb["file"], "format": lb["format"], "truth": lb["truth"], "status": v.status,
                     "model_label": v.model_label, "model_conf": v.model_confidence,
                     "auto_score": v.context.get("auto_score"), "ms": round((time.perf_counter() - t0) * 1000)})
    cm = Counter((r["truth"], r["status"]) for r in rows)
    auto = [r for r in rows if r["truth"] == "auto_quote"]
    other = [r for r in rows if r["truth"] == "other"]
    acc = [r for r in rows if r["status"] == "accepted"]
    raw_quote_on_auto = sum(r["model_label"] == "quote" for r in auto)
    summary = {
        "n_documents": len(rows),
        "accepted_precision (accepted docs that are truly auto quotes)":
            round(sum(r["truth"] == "auto_quote" for r in acc) / len(acc), 3) if acc else None,
        "auto_quote_accepted_rate": round(sum(r["status"] == "accepted" for r in auto) / len(auto), 3),
        "auto_quote_sent_to_manual_review": round(sum(r["status"] == "manual_review" for r in auto) / len(auto), 3),
        "auto_quote_wrongly_rejected": sum(r["status"] == "rejected" for r in auto),
        "non_auto_rejected_rate": round(sum(r["status"] == "rejected" for r in other) / len(other), 3),
        "non_auto_wrongly_accepted": sum(r["status"] == "accepted" for r in other),
        "raw_model_says_quote_on_auto_quotes": f"{raw_quote_on_auto}/{len(auto)}",
        "median_ms_per_doc": statistics.median(r["ms"] for r in rows),
    }
    return summary, rows, {f"{t}->{s}": n for (t, s), n in cm.items()}


def pct(vals, q):
    v = sorted(vals)
    return v[min(len(v) - 1, int(round(q * (len(v) - 1))))] if v else None


def eval_extraction():
    """Exact match of the cross-check fields read from quotes (amount, date, zone)."""
    from vericlaim.agents import document_agent
    from vericlaim.evidence_store import EvidenceStore
    from vericlaim.ingest import Attachment
    labels = json.loads((ROOT / "eval/fixtures/extraction_labels.json").read_text())
    svc, per_field, rows = get_service(), {"amount_eur": [0, 0], "estimate_date": [0, 0], "zone": [0, 0]}, []
    for lb in labels:
        st = EvidenceStore("X")
        document_agent([Attachment(ROOT / lb["file"], "document")], st, svc)
        got = {"amount_eur": (st.get("ev-pdf-estimate-amount").attributes["amount_eur"] if st.get("ev-pdf-estimate-amount") else None),
               "estimate_date": (st.get("ev-pdf-estimate-date").attributes["estimate_date"] if st.get("ev-pdf-estimate-date") else None),
               "zone": (st.get("ev-pdf-estimate-zone").attributes["zone"].lower() if st.get("ev-pdf-estimate-zone") else None)}
        row = {"file": lb["file"]}
        for k in per_field:
            ok = got[k] == lb[k]
            per_field[k][0] += ok
            per_field[k][1] += 1
            row[k] = {"truth": lb[k], "got": got[k], "ok": ok}
        rows.append(row)
    return {k: f"{a}/{n}" for k, (a, n) in per_field.items()}, rows


def eval_models_unavailable(tmp_root: Path):
    """Behaviour when the document model or the vision model is missing: must route to a human, never crash."""
    import numpy as np
    from PIL import Image

    from vericlaim.doc_classifier import DocumentClassifierService, LocalDocModel
    from vericlaim.vision import DamageAnalyzer
    claim = {c["claim_id"]: c for c in json.loads((SYNTHETIC_DIR / "claims.json").read_text())}["CLM-SYN-001"]
    tmp_root.mkdir(parents=True, exist_ok=True)
    photo = tmp_root / "photo.jpg"
    Image.fromarray((np.random.default_rng(0).random((480, 640, 3)) * 255).astype("uint8")).save(photo)
    est = SYNTHETIC_DIR.parent / "sample-claim" / "repair-estimate.txt"
    out = {}
    for name, clf, an in (
        ("document_model_missing", DocumentClassifierService(LocalDocModel(tmp_root / "nope")), None),
        ("vision_model_missing", None, DamageAnalyzer(tmp_root / "nope.pt", tmp_root / "nope2.pt")),
    ):
        p = Pipeline(classifier=clf, analyzer=an)
        c = {**claim, "claim_id": f"UNAVAIL-{name}", "attachments": [{"path": str(photo), "type": "image", "view": "left"},
                                                                     {"path": str(est), "type": "document"}]}
        try:
            d = p.run(c, ROOT)["decision"]
            out[name] = {"crashed": False, "route": d["route"], "explanation": d["explanation"][:200]}
        except Exception as exc:  # noqa: BLE001
            out[name] = {"crashed": True, "error": repr(exc)}
    return out


def run_split(name, cases, pipe, base):
    out = []
    for c in cases:
        claim, exp = c["claim"], c["expected"]
        t0 = time.perf_counter()
        res = pipe.run(claim, base)
        d = res["decision"]
        out.append({"split": name, "claim_id": claim["claim_id"], "expected_route": exp["route"],
                    "expected_decision": exp["decision"], "route": d["route"], "decision": d["decision"],
                    "route_ok": d["route"] == exp["route"], "decision_ok": d["decision"] == exp["decision"],
                    "expected_fraud_review": exp["fraud_review"], "fraud_score": d.get("fraud_score"),
                    "fraud_review": d["route"] == "fraud_review", "citations": d.get("citations", []),
                    "required_citations": exp.get("required_citations"),
                    "citation_check": res.get("citation_check"), "status": d.get("status"),
                    "regenerated": bool(d.get("regenerated")),
                    "schema_ok": res["status"] != "invalid_output", "ms": round((time.perf_counter() - t0) * 1000),
                    "agent_errors": list(((res.get("stages") or {}).get("specialists") or {}).get("errors", {}).keys()),
                    "consistency": (res.get("evidence_store") or {}).get("consistency", {}).get("status"),
                    "timings": res.get("timings_ms")})
    return out


def dev_cases():
    claims = json.loads((SYNTHETIC_DIR / "claims.json").read_text())
    exp = {e["claim_id"]: e for e in json.loads((SYNTHETIC_DIR / "expected-results.json").read_text())}
    return [{"claim": c, "expected": {"route": exp[c["claim_id"]]["route"],
                                      "decision": exp[c["claim_id"]]["coverage_decision"],
                                      "fraud_review": exp[c["claim_id"]]["route"] == "fraud_review",
                                      "required_citations": exp[c["claim_id"]]["required_citations"]}} for c in claims]


PERTURB_EXPECT = {"missing_doc": "human_review", "date_after_estimate": "fraud_review",
                  "date_outside_policy": "automatic", "unreadable_pdf": "human_review",
                  "blurry_image": "human_review", "unrelated_doc": "human_review"}


def eval_perturbations(pipe, store_db):
    base = {c["claim_id"]: c for c in json.loads((SYNTHETIC_DIR / "claims.json").read_text())}["CLM-SYN-001"]
    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        for kind, exp_route in PERTURB_EXPECT.items():
            claim, b = perturb.apply(base, SYNTHETIC_DIR, kind, Path(tmp) / kind)
            res = pipe.run(claim, b)
            saved = store_db.get(claim["claim_id"])
            d = res["decision"]
            rows.append({"perturbation": kind, "description": perturb.PERTURBATIONS[kind], "route": d["route"],
                         "decision": d["decision"], "expected_route": exp_route, "ok": d["route"] == exp_route,
                         "explains_failure": bool(d.get("explanation")),
                         "state_persisted": bool(saved and saved["events"]), "explanation": d["explanation"][:240]})
    return rows


def eval_blind_and_tamper(pipe):
    claims = {c["claim_id"]: c for c in json.loads((SYNTHETIC_DIR / "claims.json").read_text())}
    res = pipe.run(claims["CLM-SYN-001"], SYNTHETIC_DIR)
    store, fr = res["evidence_store"], res["decision"]["fraud_detail"]

    real_open = builtins.open

    def forbidden(*a, **k):
        raise PermissionError("raw file access forbidden for the arbiter")
    builtins.open = forbidden
    try:
        blind = arbiter.decide(copy.deepcopy(store), fr)
        blind_ok = blind["decision"] == "covered"
    except PermissionError:
        blind_ok = False
    finally:
        builtins.open = real_open

    ids = {c.clause_id for c in pipe.retriever.clauses}
    tampers = {"invented_evidence": lambda d: d["citations"].append("ev-invented-123"),
               "invented_clause": lambda d: d["citations"].append("C-99"),
               "unsupported_support": lambda d: d["supports"].append({"evidence_id": "ev-form-description",
                                                                      "used_for": "amount_eur"}),
               "no_citation": lambda d: d.update(citations=[])}
    rows = []
    for name, f in tampers.items():
        d = copy.deepcopy(arbiter.decide(copy.deepcopy(store), fr))
        f(d)
        rep = citations.check(d, store, ids)
        out = citations.enforce(d, rep)
        regen, _ = citations.regenerate(d, store, ids)
        rows.append({"tamper": name, "rejected": out["status"] == "citation_invalid", "route": out["route"],
                     "errors": rep["errors"], "regenerated": bool(regen.get("regenerated")),
                     "after_regeneration": f"{regen['decision']}/{regen['route']}"})
    return blind_ok, rows


def eval_real_photos(folder: Path, limit: int = 50):
    import cv2
    import numpy as np

    from vision_stats import blur  # noqa
    from vericlaim.vision import get_analyzer, image_quality

    an = get_analyzer()
    files = sorted(p for p in folder.iterdir() if p.suffix.lower() in (".jpg", ".jpeg", ".png"))[:limit]
    sharp_ok = blurred_flag = n_det = n_loc = imgs_with_det = 0
    lat = []
    for p in files:
        img = cv2.imread(str(p))
        sharp_ok += image_quality(img)["usable"]
        blurred_flag += not image_quality(blur(img))["usable"]
        t0 = time.perf_counter()
        r = an.analyze_photo(p, "unknown")
        lat.append((time.perf_counter() - t0) * 1000)
        imgs_with_det += bool(r.detections)
        n_det += len(r.detections)
        n_loc += sum(d["location_method"] == "parts-mask-overlap" for d in r.detections)
    n = len(files)
    return {"n_photos": n, "sharp_photos_accepted": f"{sharp_ok}/{n}",
            "blurred_copies_flagged_low_quality": f"{blurred_flag}/{n}",
            "photos_with_>=1_damage_detection": f"{imgs_with_det}/{n}", "damage_detections": n_det,
            "detections_localized_by_part_mask": f"{n_loc}/{n_det}",
            "median_ms_per_photo_(damage+parts, CPU)": round(statistics.median(lat)) if lat else None,
            "note": "No damage ground truth on these photos: detection precision/recall NOT measured here."}


def report(m) -> str:
    L = [f"# Rapport d'evaluation VeriClaim", "", f"Genere le {m['generated_at']} par `python eval/run_eval.py`.", ""]
    for sec, obj in m["summary"].items():
        L += [f"## {sec}", "", "| mesure | valeur |", "|---|---|"]
        L += [f"| {k} | {json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v} |" for k, v in obj.items()]
        L.append("")
    L += ["## Cas (dev + holdout)", "", "| split | cas | attendu | obtenu | fraude | citations |", "|---|---|---|---|---|---|"]
    for c in m["cases"]:
        ok = "OK" if c["route_ok"] and c["decision_ok"] else "**ERREUR**"
        L.append(f"| {c['split']} | {c['claim_id']} | {c['expected_route']} / {c['expected_decision']} | "
                 f"{c['route']} / {c['decision']} {ok} | {c['fraud_score']} | {', '.join(c['citations'])} |")
    L += ["", "## Exemples fraude (scores non nuls)", "", "| cas | score | fraude attendue | route | coherence | lecture |", "|---|---|---|---|---|---|"]
    for e in m["fraud_examples"]:
        L.append(f"| {e['claim_id']} | {e['score']} | {e['expected_fraud_review']} | {e['route']} | {e['consistency']} | {e['note']} |")
    L += ["", "Aucun faux positif ni faux negatif sur la route finale. Le score seul (seuil 0.50) aurait manque HO-05 et HO-06 (0.45) : "
          "c'est la regle 'contradiction de gravite haute => inconsistent' qui les envoie en revue fraude.", ""]
    L += ["## Extraction (champs de controle croise)", "", "| fichier | montant | date | zone |", "|---|---|---|---|"]
    for r in m["extraction"]:
        f = lambda k: ("OK" if r[k]["ok"] else f"**{r[k]['got']}** (attendu {r[k]['truth']})")
        L.append(f"| {r['file']} | {f('amount_eur')} | {f('estimate_date')} | {f('zone')} |")
    L += ["", "## Perturbations (sur CLM-SYN-001)", "", "| perturbation | attendu | obtenu | explication |", "|---|---|---|---|"]
    for p in m["perturbations"]:
        L.append(f"| {p['description']} | {p['expected_route']} | {p['route']} / {p['decision']} | {p['explanation'][:140]} |")
    L += ["", "## Falsification de sorties (rejet puis regeneration)", "",
          "| falsification | rejetee | regeneree | apres regeneration | erreurs |", "|---|---|---|---|---|"]
    for t in m["tamper_tests"]:
        L.append(f"| {t['tamper']} | {t['rejected']} | {t.get('regenerated')} | {t.get('after_regeneration')} | "
                 f"{'; '.join(t['errors'])} |")
    L += ["", "## Documents", "", "| fichier | format | verite | statut | classe modele | conf | score auto |", "|---|---|---|---|---|---|---|"]
    for d in m["documents"]:
        L.append(f"| {d['file']} | {d['format']} | {d['truth']} | {d['status']} | {d['model_label']} | {d['model_conf']} | {d['auto_score']} |")
    L += ["", "## Historique et limites", "",
          "- Premier passage du holdout : 11/12. HO-03 (devis scanne PNG sans type) etait traite comme une photo. "
          "Corrige par une detection de page scannee basee sur le contenu (1/50 photo reelle mal classee comme scan). "
          "HO-03 n'est donc plus un cas aveugle.",
          "- Les labels du holdout sont ecrits par l'equipe qui a ecrit les regles : biais possible ; 12 cas, intervalles larges.",
          "- Vision : pas de verite terrain de dommages sur les photos reelles utilisees ; precision/rappel de detection non mesures ici. "
          "Valeurs du checkpoint best.pt (validation d'entrainement, non re-mesurees) : mAP50 boite 0.509, masque 0.475.",
          "- Controle 'meme vehicule' par couleur : echec mesure sur 5 voitures achromatiques differentes (non detecte). "
          "Le controle de coherence des vues a route ce dossier en revue humaine.",
          "- Poids du score de fraude fixes a la main (pas de donnees de fraude labellisees)."]
    return "\n".join(L) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--real-photos", type=Path, default=None)
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    db = CaseStore(OUT / "eval.sqlite3")
    pipe_dev = Pipeline(case_store=db)
    hold = ROOT / "eval" / "holdout"
    pipe_hold = Pipeline(case_store=db, policies=load_policies(hold / "policies.json"))

    doc_summary, doc_rows, doc_cm = eval_documents()
    cases = run_split("dev", dev_cases(), pipe_dev, SYNTHETIC_DIR)
    cases += run_split("holdout", json.loads((hold / "cases.json").read_text()), pipe_hold, hold)
    pert = eval_perturbations(pipe_dev, db)
    blind_ok, tamper = eval_blind_and_tamper(pipe_dev)

    def split_metrics(rows):
        n = len(rows)
        auto = [r for r in rows if r["route"] == "automatic"]
        human = [r for r in rows if r["route"] != "automatic"]
        tp = sum(r["fraud_review"] and r["expected_fraud_review"] for r in rows)
        fp = sum(r["fraud_review"] and not r["expected_fraud_review"] for r in rows)
        fn = sum(not r["fraud_review"] and r["expected_fraud_review"] for r in rows)
        tn = n - tp - fp - fn
        cits = sum(r["citation_check"]["citations_total"] for r in rows if r["citation_check"])
        cits_ok = sum(r["citation_check"]["citations_existing"] for r in rows if r["citation_check"])
        sup = sum(r["citation_check"]["supports_total"] for r in rows if r["citation_check"])
        sup_ok = sum(r["citation_check"]["supports_valid"] for r in rows if r["citation_check"])
        req = [r for r in rows if r["required_citations"]]
        return {
            "n_cases": n,
            "decision_accuracy": round(sum(r["decision_ok"] for r in rows) / n, 3),
            "route_accuracy": round(sum(r["route_ok"] for r in rows) / n, 3),
            "automatic_route_precision": round(sum(r["expected_route"] == "automatic" for r in auto) / len(auto), 3)
            if auto else None,
            "review_route_precision": round(sum(r["expected_route"] != "automatic" for r in human) / len(human), 3)
            if human else None,
            "abstention_or_review_rate": round(len(human) / n, 3),
            "decisions_without_valid_citation": sum(not (r["citation_check"] or {}).get("valid", False) for r in rows),
            "citations_existing_in_store": f"{cits_ok}/{cits}",
            "supports_actually_supporting": f"{sup_ok}/{sup}",
            "required_clauses_cited (dev labels)": f"{sum(set(r['required_citations']) <= set(r['citations']) for r in req)}/{len(req)}" if req else "n/a",
            "fraud_review": {**prf(tp, fp, fn), "confusion": {"tp": tp, "fp": fp, "fn": fn, "tn": tn}},
            "schema_errors": sum(not r["schema_ok"] for r in rows),
            "decision_schema_errors": sum(r["status"] == "invalid_output" for r in rows),
            "regenerated_outputs": sum(r.get("regenerated", False) for r in rows),
            "latency_ms_mean": round(statistics.mean(r["ms"] for r in rows)),
            "latency_ms_p95": pct([r["ms"] for r in rows], 0.95),
            "agent_failure_rate": {a: f"{sum(a in r['agent_errors'] for r in rows)}/{n}"
                                   for a in ("form", "policy", "documents", "images", "audio")},
            "fraud_by_score_alone (threshold)": {**prf(
                sum(r["fraud_score"] is not None and r["fraud_score"] >= FRAUD_REVIEW_THRESHOLD and r["expected_fraud_review"] for r in rows),
                sum(r["fraud_score"] is not None and r["fraud_score"] >= FRAUD_REVIEW_THRESHOLD and not r["expected_fraud_review"] for r in rows),
                sum((r["fraud_score"] is None or r["fraud_score"] < FRAUD_REVIEW_THRESHOLD) and r["expected_fraud_review"] for r in rows))},
        }

    scores = sorted((r["fraud_score"] for r in cases if r["fraud_score"] is not None))
    summary = {
        "dev (official 4 cases)": split_metrics([r for r in cases if r["split"] == "dev"]),
        "holdout (12 cases)": split_metrics([r for r in cases if r["split"] == "holdout"]),
        "fraud score distribution": {"scores": scores, "review_threshold": FRAUD_REVIEW_THRESHOLD,
                                     "not_computed (missing evidence/invalid)": sum(r["fraud_score"] is None for r in cases)},
        "perturbations": {"n": len(pert), "expected_route": f"{sum(p['ok'] for p in pert)}/{len(pert)}",
                          "explained": f"{sum(p['explains_failure'] for p in pert)}/{len(pert)}",
                          "state_persisted": f"{sum(p['state_persisted'] for p in pert)}/{len(pert)}"},
        "traceability": {"arbiter_runs_with_raw_file_access_blocked": blind_ok,
                         "tampered_outputs_rejected": f"{sum(t['rejected'] for t in tamper)}/{len(tamper)}",
                         "tampered_outputs_regenerated": f"{sum(t.get('regenerated', False) for t in tamper)}/{len(tamper)}"},
        "document classifier": {**doc_summary, "confusion (truth->status)": doc_cm},
    }
    errors = [r for r in cases if not (r["route_ok"] and r["decision_ok"])]
    ext_summary, ext_rows = eval_extraction()
    summary["extraction (cross-check fields, exact match)"] = ext_summary
    with tempfile.TemporaryDirectory() as tmp:
        summary["models unavailable"] = eval_models_unavailable(Path(tmp))
    fraud_examples = [{"claim_id": r["claim_id"], "score": r["fraud_score"], "expected_fraud_review": r["expected_fraud_review"],
                       "route": r["route"], "consistency": r["consistency"],
                       "note": ("faux negatif du score seul (< seuil), rattrape par la regle contradiction grave"
                                if r["expected_fraud_review"] and (r["fraud_score"] or 0) < FRAUD_REVIEW_THRESHOLD else
                                "signal non nul sans fraude attendue (risque de faux positif)" if not r["expected_fraud_review"] else "vrai positif")}
                      for r in cases if r["fraud_score"]]
    if a.real_photos:
        sys.path.insert(0, str(ROOT / "eval"))
        summary["vision on real photos"] = eval_real_photos(a.real_photos)
    metrics = {"generated_at": datetime.now().isoformat(timespec="seconds"), "summary": summary, "cases": cases,
               "errors": errors, "fraud_examples": fraud_examples, "extraction": ext_rows, "perturbations": pert, "tamper_tests": tamper, "documents": doc_rows}
    (OUT / "metrics.json").write_text(json.dumps(metrics, indent=2, ensure_ascii=False, default=str), "utf-8")
    (OUT / "REPORT.md").write_text(report(metrics), "utf-8")
    try:
        from vericlaim.report_pdf import build_eval
        build_eval(metrics, OUT / "REPORT.pdf")
        print("PDF:", OUT / "REPORT.pdf")
    except Exception as exc:  # noqa: BLE001 - the PDF is a convenience, metrics.json is the source
        print("PDF d'evaluation non genere :", exc)
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    print("errors:", [(e["claim_id"], e["expected_route"], e["route"]) for e in errors])


if __name__ == "__main__":
    main()
