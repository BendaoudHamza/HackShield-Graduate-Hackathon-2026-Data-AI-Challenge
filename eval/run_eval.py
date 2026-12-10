"""Evaluation harness (owner: Data/Bilal; written by AI as a starter).

python eval/run_eval.py --split official     # the 4 organiser cases
python eval/run_eval.py --split dev          # tune here
python eval/run_eval.py --split test         # report final numbers here, never tune on it
Outputs results/eval/<split>.json, <split>.md and (if matplotlib is installed) <split>-curves.png
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from vericlaim.pipeline import load_inputs, process_claim  # noqa: E402
from vericlaim.vision.phash import PhotoRegistry  # noqa: E402

DATASETS = {"official": ROOT / "data" / "synthetic-dataset", "dev": ROOT / "data" / "generated" / "dev",
            "test": ROOT / "data" / "generated" / "test", "vehide": ROOT / "data" / "generated" / "vehide"}
ROUTES = ["automatic", "human_review", "fraud_review"]
DECISIONS = ["covered", "not_covered", "undetermined"]
# ---- ASSUMPTIONS for the business slide (state them as assumptions in the report) ----
MANUAL_MINUTES_PER_CLAIM, ADJUSTER_EUR_PER_HOUR = 25.0, 30.0
HUMAN_REVIEW_MINUTES = 10.0     # a flagged claim still needs a person, but with a ready-made file
COMPUTE_EUR_PER_CPU_HOUR = 0.05  # no LLM in the core: cost is CPU only


def pct(a, b):
    return round(100 * a / b, 1) if b else None


def percentile(vals, q):
    s = sorted(vals)
    return round(s[min(len(s) - 1, int(round(q * (len(s) - 1))))], 2) if s else None


def matrix(pairs, labels):
    m = {e: {p: 0 for p in labels} for e in labels}
    for e, p in pairs:
        m[e][p] += 1
    return m


def prf(tp, fp, fn):
    p, r = tp / (tp + fp) if tp + fp else 0.0, tp / (tp + fn) if tp + fn else 0.0
    return round(p, 3), round(r, 3), round(2 * p * r / (p + r), 3) if p + r else 0.0


def make_vision(kind: str, ds: Path):
    """none -> raster photos become low_quality; model -> trained model; oracle -> ground-truth annotations."""
    if kind == "none":
        return None
    if kind == "oracle":
        from vericlaim.vision.backends import OracleVision
        return OracleVision(json.loads((ds / "vehide-gt.json").read_text(encoding="utf-8"))["images"])
    from vericlaim.vision.backends import load_default_vision
    v = load_default_vision()
    if v is None:
        raise SystemExit("models/vision.json not found: run `python -m vericlaim.vision.train` first.")
    return v


def evaluate(split: str, dataset: Path | None = None, vision: str = "none") -> dict:
    ds = Path(dataset or DATASETS[split])
    claims, policies, clauses = load_inputs(ds)
    vis, registry = make_vision(vision, ds), PhotoRegistry()
    exp = {e["claim_id"]: e for e in json.loads((ds / "expected-results.json").read_text(encoding="utf-8"))}
    rows = []
    for raw in claims:
        d, store = process_claim(raw, policies, clauses, ds, vision=vis, registry=registry)
        e = exp[d.claim_id]
        valid = (store.ids() | store.clause_ids()) if store else set()
        rows.append({
            "claim_id": d.claim_id, "scenario": e.get("scenario", "official"), "difficulty": e.get("difficulty", "official"),
            "exp_decision": e["coverage_decision"], "exp_route": e["route"], "exp_fraud": e["fraud_risk"],
            "decision": d.decision, "route": d.route, "fraud": d.fraud_level, "score": d.fraud_score,
            "status": d.status, "confidence": d.confidence, "latency_ms": d.latency_ms or 0.0,
            "cites_required": set(e["required_citations"]) <= set(d.citations),
            "cites_valid": d.status != "citation_invalid" and all(c in valid for c in d.citations),
        })
    n = len(rows)
    ok_dec = [r for r in rows if r["decision"] == r["exp_decision"]]
    ok_route = [r for r in rows if r["route"] == r["exp_route"]]
    ok_both = [r for r in rows if r["decision"] == r["exp_decision"] and r["route"] == r["exp_route"]]
    auto = [r for r in rows if r["route"] == "automatic"]
    auto_bad = [r for r in auto if r["decision"] != r["exp_decision"] or r["exp_route"] != "automatic"]
    # fraud triage: positive = a human should look for contradictions (expected route fraud_review)
    tp = sum(r["route"] == "fraud_review" and r["exp_route"] == "fraud_review" for r in rows)
    fp = sum(r["route"] == "fraud_review" and r["exp_route"] != "fraud_review" for r in rows)
    fn = sum(r["route"] != "fraud_review" and r["exp_route"] == "fraud_review" for r in rows)
    tn = n - tp - fp - fn
    p, r_, f1 = prf(tp, fp, fn)
    # score-threshold sweep (risk/coverage curve): flag if score >= t
    sweep = []
    for t in [x / 20 for x in range(1, 20)]:
        ttp = sum(x["score"] >= t and x["exp_route"] == "fraud_review" for x in rows)
        tfp = sum(x["score"] >= t and x["exp_route"] != "fraud_review" for x in rows)
        tfn = sum(x["score"] < t and x["exp_route"] == "fraud_review" for x in rows)
        pp, rr, ff = prf(ttp, tfp, tfn)
        sweep.append({"threshold": t, "precision": pp, "recall": rr, "f1": ff, "flag_rate": pct(ttp + tfp, n)})
    by_sc = defaultdict(lambda: [0, 0])
    for x in rows:
        by_sc[x["scenario"]][0] += x["decision"] == x["exp_decision"] and x["route"] == x["exp_route"]
        by_sc[x["scenario"]][1] += 1
    by_diff = defaultdict(lambda: [0, 0])
    for x in rows:
        by_diff[x["difficulty"]][0] += x["decision"] == x["exp_decision"] and x["route"] == x["exp_route"]
        by_diff[x["difficulty"]][1] += 1
    lat = [x["latency_ms"] for x in rows]
    mean_ms = sum(lat) / n if n else 0
    auto_rate = len(auto) / n if n else 0
    manual = MANUAL_MINUTES_PER_CLAIM / 60 * ADJUSTER_EUR_PER_HOUR
    ours = (1 - auto_rate) * HUMAN_REVIEW_MINUTES / 60 * ADJUSTER_EUR_PER_HOUR + mean_ms / 3.6e6 * COMPUTE_EUR_PER_CPU_HOUR
    errors = [{k: x[k] for k in ("claim_id", "scenario", "exp_decision", "decision", "exp_route", "route", "exp_fraud", "fraud", "score")}
              for x in rows if x["decision"] != x["exp_decision"] or x["route"] != x["exp_route"]]
    return {
        "split": split if split != "vehide" else f"vehide-{vision}", "vision": vision, "n_claims": n,
        "decision_accuracy_pct": pct(len(ok_dec), n), "route_accuracy_pct": pct(len(ok_route), n),
        "exact_match_pct": pct(len(ok_both), n), "fraud_level_accuracy_pct": pct(sum(x["fraud"] == x["exp_fraud"] for x in rows), n),
        "human_review_rate_pct": pct(n - len(auto), n),
        "expected_human_review_rate_pct": pct(sum(x["exp_route"] != "automatic" for x in rows), n),
        "automatic_decision_precision_pct": pct(len(auto) - len(auto_bad), len(auto)),
        "wrong_automatic_decisions": len(auto_bad),
        "fraud_triage": {"tp": tp, "fp": fp, "fn": fn, "tn": tn, "precision": p, "recall": r_, "f1": f1},
        "citations_required_present_pct": pct(sum(x["cites_required"] for x in rows), n),
        "citations_valid_pct": pct(sum(x["cites_valid"] for x in rows), n),
        "status_counts": dict(Counter(x["status"] for x in rows)),
        "latency_ms": {"mean": round(mean_ms, 2), "p95": percentile(lat, 0.95), "max": round(max(lat), 2) if lat else None},
        "cost_per_claim_eur": {"manual_baseline": round(manual, 2), "veriClaim_estimate": round(ours, 3),
                               "saving_pct": round(100 * (1 - ours / manual), 1),
                               "assumptions": {"manual_min": MANUAL_MINUTES_PER_CLAIM, "eur_per_hour": ADJUSTER_EUR_PER_HOUR,
                                               "review_min": HUMAN_REVIEW_MINUTES, "cpu_eur_per_hour": COMPUTE_EUR_PER_CPU_HOUR}},
        "route_confusion": matrix([(x["exp_route"], x["route"]) for x in rows], ROUTES),
        "decision_confusion": matrix([(x["exp_decision"], x["decision"]) for x in rows], DECISIONS),
        "by_scenario_exact_pct": {k: pct(v[0], v[1]) for k, v in by_sc.items()},
        "by_difficulty_exact_pct": {k: pct(v[0], v[1]) for k, v in by_diff.items()},
        "score_sweep": sweep, "errors": errors,
    }


def to_markdown(m: dict) -> str:
    f = m["fraud_triage"]
    L = [f"# Evaluation - split `{m['split']}` ({m['n_claims']} dossiers)", "",
         "| Metrique | Valeur |", "|---|---|",
         f"| Exactitude decision | {m['decision_accuracy_pct']} % |", f"| Exactitude routage | {m['route_accuracy_pct']} % |",
         f"| Decision + routage corrects | {m['exact_match_pct']} % |", f"| Niveau de fraude correct | {m['fraud_level_accuracy_pct']} % |",
         f"| Taux de revue humaine (predit / attendu) | {m['human_review_rate_pct']} % / {m['expected_human_review_rate_pct']} % |",
         f"| Precision des decisions automatiques | {m['automatic_decision_precision_pct']} % ({m['wrong_automatic_decisions']} erreurs) |",
         f"| Fraude (triage) precision / rappel / F1 | {f['precision']} / {f['recall']} / {f['f1']} |",
         f"| Citations requises presentes | {m['citations_required_present_pct']} % |", f"| Citations valides | {m['citations_valid_pct']} % |",
         f"| Latence moyenne / p95 / max | {m['latency_ms']['mean']} / {m['latency_ms']['p95']} / {m['latency_ms']['max']} ms |",
         f"| Cout par dossier (manuel -> VeriClaim) | {m['cost_per_claim_eur']['manual_baseline']} EUR -> {m['cost_per_claim_eur']['veriClaim_estimate']} EUR ({m['cost_per_claim_eur']['saving_pct']} %, hypotheses) |",
         "", "## Matrice de confusion du routage (lignes = attendu)", "", "| attendu \\ predit | " + " | ".join(ROUTES) + " |",
         "|---|" + "---|" * len(ROUTES)]
    for e in ROUTES:
        L.append(f"| {e} | " + " | ".join(str(m["route_confusion"][e][p]) for p in ROUTES) + " |")
    L += ["", f"Fraude : TP={f['tp']} FP={f['fp']} FN={f['fn']} TN={f['tn']}", "", "## Exactitude par scenario", ""]
    L += [f"- {k} : {v} %" for k, v in sorted(m["by_scenario_exact_pct"].items(), key=lambda kv: kv[1])]
    L += ["", f"Par difficulte : {m['by_difficulty_exact_pct']}", "", "## Erreurs (faux positifs / faux negatifs / autres)", ""]
    L += [f"- {e['claim_id']} [{e['scenario']}] attendu {e['exp_decision']}/{e['exp_route']}, obtenu {e['decision']}/{e['route']} (score {e['score']})"
          for e in m["errors"]] or ["- aucune"]
    return "\n".join(L) + "\n"


def save(m: dict, out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / f"{m['split']}.json").write_text(json.dumps(m, indent=2), encoding="utf-8")
    (out_dir / f"{m['split']}.md").write_text(to_markdown(m), encoding="utf-8")
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        s = m["score_sweep"]
        fig, ax = plt.subplots(figsize=(6, 4))
        ax.plot([x["threshold"] for x in s], [x["precision"] for x in s], label="precision")
        ax.plot([x["threshold"] for x in s], [x["recall"] for x in s], label="rappel")
        ax.plot([x["threshold"] for x in s], [x["f1"] for x in s], label="F1")
        ax.axvline(0.30, ls=":", c="grey"), ax.axvline(0.60, ls="--", c="grey")
        ax.set_xlabel("seuil sur le score de fraude"), ax.set_ylim(0, 1.05), ax.legend(), ax.set_title(f"Triage fraude - {m['split']}")
        fig.tight_layout(), fig.savefig(out_dir / f"{m['split']}-curves.png", dpi=150), plt.close(fig)
    except ImportError:
        pass


def compare_stages(out_dir: Path) -> str:
    """Stage-wise error analysis: what does the vision stage cost the final decision?"""
    rows = {k: evaluate("vehide", vision=k) for k in ("oracle", "model", "none")}
    for r in rows.values():
        save(r, out_dir)
    L = ["# Erreurs par etape : impact de la vision sur la decision finale (photos VehiDE reelles)", "",
         "| Vision | Decision + routage corrects | Decisions auto fausses | Taux de revue humaine | Fraude F1 |", "|---|---|---|---|---|"]
    names = {"oracle": "Parfaite (annotations)", "model": "Modele entraine", "none": "Aucune"}
    for k, r in rows.items():
        L.append(f"| {names[k]} | {r['exact_match_pct']} % | {r['wrong_automatic_decisions']} | {r['human_review_rate_pct']} % | {r['fraud_triage']['f1']} |")
    o, m = rows["oracle"], rows["model"]
    L += ["", f"Cout des erreurs de vision = {round(o['exact_match_pct'] - m['exact_match_pct'], 1)} points de decision+routage "
          "(oracle moins modele).", "", "## Erreurs du modele entraine", ""]
    L += [f"- {e['claim_id']} [{e['scenario']}] attendu {e['exp_decision']}/{e['exp_route']}, obtenu {e['decision']}/{e['route']}"
          for e in m["errors"]] or ["- aucune"]
    text = "\n".join(L) + "\n"
    (out_dir / "vehide-stages.md").write_text(text, encoding="utf-8")
    return text


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", choices=list(DATASETS), default="official")
    ap.add_argument("--vision", choices=["none", "model", "oracle"], default="none")
    ap.add_argument("--compare", action="store_true", help="vehide only: oracle vs model vs none")
    a = ap.parse_args()
    if a.compare:
        print(compare_stages(ROOT / "results" / "eval"))
    else:
        res = evaluate(a.split, vision=a.vision)
        save(res, ROOT / "results" / "eval")
        print(to_markdown(res))
