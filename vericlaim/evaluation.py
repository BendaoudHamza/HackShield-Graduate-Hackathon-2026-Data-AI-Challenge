"""Evaluation chiffree sur un split du jeu data/eval/<split>/ (voir docs/EVALUATION_PROTOCOL.md).

Metriques (RESULTS_EXPECTATIONS.md) : exactitude des decisions et du routage, matrice de
confusion, taux de revue humaine, citations valides, fraude (precision/rappel/F1/AUC),
extraction par champ, latence moyenne/p95, echecs par etape, cout estime.
"""

from __future__ import annotations

import hashlib
import json
import platform
import statistics
import time
from collections import Counter, defaultdict
from pathlib import Path

from . import validator
from .orchestrator import DEFAULT_CONTRACT, ROOT, Pipeline

ROUTES = ["automatic", "human_review", "fraud_review"]
DECISIONS = ["covered", "not_covered", "undetermined"]
# hypothese de cout : instance CPU cloud generique ~0.05 USD / vCPU-heure, aucun appel API payant
CPU_COST_PER_HOUR = 0.05


def code_fingerprint() -> str:
    """Empreinte SHA-256 du code du pipeline (preuve de gel avant le passage sur le test)."""
    h = hashlib.sha256()
    for p in sorted((ROOT / "vericlaim").rglob("*.py")):
        if p.name == "evaluation.py":
            continue
        h.update(p.relative_to(ROOT).as_posix().encode())
        h.update(p.read_bytes().replace(b"\r\n", b"\n"))
    return h.hexdigest()


def _vision_status() -> str:
    from . import vision

    m = vision.get_damage_model()
    return m.name if m is not None else f"aucun ({vision.LOAD_ERROR})"


def _prf(tp: int, fp: int, fn: int) -> dict:
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    f = 2 * p * r / (p + r) if p + r else 0.0
    return {"precision": round(p, 3), "recall": round(r, 3), "f1": round(f, 3)}


def _pct(x: float) -> str:
    return f"{100 * x:.1f} %"


def _auc(scores: list[float], labels: list[bool]) -> float | None:
    pos = [s for s, l in zip(scores, labels) if l]
    neg = [s for s, l in zip(scores, labels) if not l]
    if not pos or not neg:
        return None
    wins = sum((p > n) + 0.5 * (p == n) for p in pos for n in neg)
    return round(wins / (len(pos) * len(neg)), 3)


def _core_rates(rows: list[dict]) -> dict:
    """Metriques principales recalculables sur un echantillon (pour le bootstrap)."""
    n = len(rows)
    joint = sum(r["pred_decision"] == r["exp_decision"] and r["pred_route"] == r["exp_route"] for r in rows)
    auto = [r for r in rows if r["pred_route"] == "automatic"]
    auto_ok = sum(r["exp_route"] == "automatic" and r["pred_decision"] == r["exp_decision"] for r in auto)
    tp = sum(r["fraud_label"] and r["pred_route"] == "fraud_review" for r in rows)
    fp = sum((not r["fraud_label"]) and r["pred_route"] == "fraud_review" for r in rows)
    fn = sum(r["fraud_label"] and r["pred_route"] != "fraud_review" for r in rows)
    prf = _prf(tp, fp, fn)
    return {
        "decision_accuracy": sum(r["pred_decision"] == r["exp_decision"] for r in rows) / n,
        "route_accuracy": sum(r["pred_route"] == r["exp_route"] for r in rows) / n,
        "joint_accuracy": joint / n,
        "human_review_rate": sum(r["pred_route"] != "automatic" for r in rows) / n,
        "automatic_precision": auto_ok / len(auto) if auto else None,
        "fraud_precision": prf["precision"] if tp + fp else None,
        "fraud_recall": prf["recall"] if tp + fn else None,
        "fraud_f1": prf["f1"] if tp + fp and tp + fn else None,
    }


def wilson(k: int, n: int, z: float = 1.96) -> list[float] | None:
    """Intervalle de Wilson a 95 % : reste informatif quand k = 0 ou k = n (ou le bootstrap degenere)."""
    if n == 0:
        return None
    p = k / n
    den = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / den
    half = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5) / den
    return [round(max(0.0, centre - half), 3), round(min(1.0, centre + half), 3)]


def wilson_table(rows: list[dict]) -> dict:
    auto = [r for r in rows if r["pred_route"] == "automatic"]
    flagged = [r for r in rows if r["pred_route"] == "fraud_review"]
    frauds = [r for r in rows if r["fraud_label"]]
    def ok(r):
        return r["pred_decision"] == r["exp_decision"] and r["pred_route"] == r["exp_route"]
    items = {
        "joint_accuracy": (sum(ok(r) for r in rows), len(rows)),
        "automatic_precision": (sum(r["exp_route"] == "automatic" and r["pred_decision"] == r["exp_decision"]
                                    for r in auto), len(auto)),
        "fraud_precision": (sum(r["fraud_label"] for r in flagged), len(flagged)),
        "fraud_recall": (sum(r["pred_route"] == "fraud_review" for r in frauds), len(frauds)),
    }
    return {k: {"k": a, "n": b, "ci95": wilson(a, b)} for k, (a, b) in items.items()}


def bootstrap_ci(rows: list[dict], n_boot: int = 2000, seed: int = 0, alpha: float = 0.05) -> dict:
    """Intervalles de confiance a 95 % (bootstrap percentile, reechantillonnage des dossiers)."""
    import random

    rng = random.Random(seed)
    samples: dict[str, list[float]] = defaultdict(list)
    for _ in range(n_boot):
        draw = [rows[rng.randrange(len(rows))] for _ in rows]
        for k, v in _core_rates(draw).items():
            if v is not None:
                samples[k].append(v)
    point = _core_rates(rows)
    out = {}
    for k, vals in samples.items():
        vals.sort()
        lo = vals[int(alpha / 2 * len(vals))]
        hi = vals[min(len(vals) - 1, int((1 - alpha / 2) * len(vals)))]
        out[k] = {"value": round(point[k], 3) if point[k] is not None else None,
                  "ci95": [round(lo, 3), round(hi, 3)]}
    return out


def official_cases() -> list[dict]:
    """Les 4 cas imposes (data/synthetic-dataset), evalues avec le meme pipeline."""
    ds = ROOT / "data" / "synthetic-dataset"
    expected = json.loads((ds / "expected-results.json").read_text("utf-8"))
    pipe = Pipeline(ds / "policies.json", DEFAULT_CONTRACT)
    out = []
    for e in expected:
        d = pipe.run_file(ds / "claims.json", e["claim_id"]).decision
        out.append({
            "claim_id": e["claim_id"],
            "expected": f"{e['coverage_decision']}/{e['route']}/{e['fraud_risk']}",
            "predicted": f"{d.decision}/{d.route}/{d.fraud_risk}",
            "required_citations": e["required_citations"],
            "citations_ok": set(e["required_citations"]) <= set(d.citations),
            "all_ok": (d.decision == e["coverage_decision"] and d.route == e["route"]
                       and d.fraud_risk == e["fraud_risk"] and set(e["required_citations"]) <= set(d.citations)),
            "fraud_score": d.fraud_score, "eligible_amount_eur": d.eligible_amount_eur,
        })
    return out


def evaluate(split: str, out_dir: Path | None = None) -> dict:
    # dossiers construits a partir de vraies photos VehiDE (generes localement, non commites)
    if split.startswith("vehide-"):
        sdir = ROOT / "data" / "vehide-claims" / split.removeprefix("vehide-")
    else:
        sdir = ROOT / "data" / "eval" / split
    labels = json.loads((sdir / "labels.json").read_text("utf-8"))
    pipe = Pipeline(sdir / "policies.json", DEFAULT_CONTRACT)
    clause_ids = pipe.retriever.ids()
    out_dir = out_dir or ROOT / "results" / "eval" / split
    out_dir.mkdir(parents=True, exist_ok=True)

    rows = []
    t_all = time.perf_counter()
    for lab in labels:
        res = pipe.run_file(sdir / "claims.json", lab["claim_id"])
        d, store = res.decision, res.evidence_store
        invalid = validator.invalid_citations(d, store, clause_ids) if store else []
        ev = {e.attributes.get("kind"): e for e in (store.evidences if store else [])}
        imgs = {e.source_ref.split("#")[0]: e.attributes.get("damaged")
                for e in (store.evidences if store else []) if e.attributes.get("kind") == "image_damage"}
        rows.append({
            "claim_id": lab["claim_id"], "scenario": lab["scenario"],
            "exp_decision": lab["expected_decision"], "exp_route": lab["expected_route"],
            "pred_decision": d.decision, "pred_route": d.route,
            "fraud_label": lab["fraud_label"], "fraud_score": d.fraud_score, "fraud_risk": d.fraud_risk,
            "required": lab["required_citations"], "citations": d.citations, "invalid_citations": invalid,
            "exp_eligible": lab["expected_eligible_eur"], "pred_eligible": d.eligible_amount_eur,
            "status": d.status, "confidence": d.confidence, "total_ms": res.total_ms,
            "errors": [f"{e.state.value}@{e.step}: {e.message}" for e in d.errors],
            "trace": [(t.step, t.status, t.duration_ms) for t in res.trace],
            "truth": lab["truth"],
            "extracted": {
                "estimate_amount": ev["estimate_amount"].attributes["amount_eur"] if "estimate_amount" in ev else None,
                "estimate_date": ev["estimate_date"].attributes["date"] if "estimate_date" in ev else None,
                "incident_type": ev["incident_type"].attributes["incident_type"] if "incident_type" in ev else None,
                "images_damaged": imgs,
            },
            "explanation": d.explanation,
        })
    wall = time.perf_counter() - t_all
    n = len(rows)

    # ------------------------------------------------------------ decision et routage
    dec_ok = [r["pred_decision"] == r["exp_decision"] for r in rows]
    route_ok = [r["pred_route"] == r["exp_route"] for r in rows]
    joint_ok = [a and b for a, b in zip(dec_ok, route_ok)]
    confusion = {e: {p: 0 for p in ROUTES} for e in ROUTES}
    for r in rows:
        confusion[r["exp_route"]][r["pred_route"]] += 1
    per_route = {}
    for c in ROUTES:
        tp = confusion[c][c]
        fp = sum(confusion[e][c] for e in ROUTES if e != c)
        fn = sum(confusion[c][p] for p in ROUTES if p != c)
        per_route[c] = {**_prf(tp, fp, fn), "support": tp + fn}
    dec_conf = {e: {p: 0 for p in DECISIONS} for e in DECISIONS}
    for r in rows:
        dec_conf[r["exp_decision"]][r["pred_decision"]] += 1

    pred_auto = [r for r in rows if r["pred_route"] == "automatic"]
    auto_correct = [r for r in pred_auto if r["exp_route"] == "automatic" and r["pred_decision"] == r["exp_decision"]]
    unsafe_auto = [r for r in pred_auto if not (r["exp_route"] == "automatic"
                                                and r["pred_decision"] == r["exp_decision"])]
    safe_deferral = [r for r in rows if r["exp_route"] == "automatic" and r["pred_route"] != "automatic"]

    # ------------------------------------------------------------ citations
    no_invalid = [not r["invalid_citations"] for r in rows]
    decided = [r for r in rows if r["pred_decision"] in ("covered", "not_covered")]
    decided_with_valid = [r for r in decided if not r["invalid_citations"]
                          and any(c.startswith("ev-") for c in r["citations"])
                          and any(c in clause_ids for c in r["citations"])]
    req_ok = [set(r["required"]) <= set(r["citations"]) for r in rows]
    req_ok_when_route_ok = [set(r["required"]) <= set(r["citations"]) for r, ok in zip(rows, route_ok) if ok]

    # ------------------------------------------------------------ montant
    elig = [r for r in rows if r["exp_decision"] == "covered" and r["pred_decision"] == "covered"]
    elig_ok = [r for r in elig if r["pred_eligible"] is not None and r["exp_eligible"] is not None
               and abs(r["pred_eligible"] - r["exp_eligible"]) < 0.01]

    # ------------------------------------------------------------ fraude
    y = [r["fraud_label"] for r in rows]
    yhat = [r["pred_route"] == "fraud_review" for r in rows]
    tp = sum(a and b for a, b in zip(y, yhat))
    fp = sum((not a) and b for a, b in zip(y, yhat))
    fn = sum(a and not b for a, b in zip(y, yhat))
    tn = n - tp - fp - fn
    scores = [r["fraud_score"] for r in rows]
    sweep = []
    for th in (0.2, 0.3, 0.4, 0.5, 0.6, 0.7):
        p_ = [s >= th for s in scores]
        stp = sum(a and b for a, b in zip(y, p_))
        sfp = sum((not a) and b for a, b in zip(y, p_))
        sfn = sum(a and not b for a, b in zip(y, p_))
        sweep.append({"threshold": th, **_prf(stp, sfp, sfn), "flagged": sum(p_)})
    pos_scores = [s for s, l in zip(scores, y) if l]
    neg_scores = [s for s, l in zip(scores, y) if not l]

    # ------------------------------------------------------------ extraction par champ
    def field_acc(pairs):
        pairs = list(pairs)
        return {"accuracy": round(sum(a == b for a, b in pairs) / len(pairs), 3) if pairs else None,
                "n": len(pairs)}

    readable = [r for r in rows if r["truth"]["estimate"]]
    ext = {
        "estimate_amount": field_acc((r["extracted"]["estimate_amount"], r["truth"]["estimate"]["amount_eur"])
                                     for r in readable),
        "estimate_date": field_acc((r["extracted"]["estimate_date"], r["truth"]["estimate"]["date"])
                                   for r in readable),
        "estimate_amount_pdf": field_acc((r["extracted"]["estimate_amount"], r["truth"]["estimate"]["amount_eur"])
                                         for r in readable if r["truth"]["document_format"] == "pdf"),
        "incident_type_all": field_acc((r["extracted"]["incident_type"], r["truth"]["incident_type"]) for r in rows),
        "incident_type_inferred": field_acc((r["extracted"]["incident_type"], r["truth"]["incident_type"])
                                            for r in rows if not r["truth"]["incident_type_given"]),
        "image_damaged_svg": field_acc((r["extracted"]["images_damaged"].get(f), v)
                                       for r in rows for f, v in r["truth"]["images_damaged"].items()
                                       if f.endswith(".svg")),
        "image_damaged_photo": field_acc((r["extracted"]["images_damaged"].get(f), v)
                                         for r in rows for f, v in r["truth"]["images_damaged"].items()
                                         if not f.endswith(".svg")),
    }

    # ------------------------------------------------------------ exploitation
    lat = sorted(r["total_ms"] for r in rows)
    p95 = lat[min(n - 1, int(round(0.95 * (n - 1))))]
    step_stats = defaultdict(lambda: {"runs": 0, "failed": 0, "ms": []})
    for r in rows:
        for step, status, ms in r["trace"]:
            s = step_stats[step]
            s["runs"] += 1
            s["failed"] += status == "failed"
            s["ms"].append(ms)
    steps = {k: {"runs": v["runs"], "failure_rate": round(v["failed"] / v["runs"], 3),
                 "mean_ms": round(statistics.mean(v["ms"]), 2)} for k, v in step_stats.items()}
    err_states = Counter(e.split("@")[0] for r in rows for e in r["errors"])
    mean_s = statistics.mean(lat) / 1000

    # ------------------------------------------------------------ par scenario
    per_scen = defaultdict(lambda: {"n": 0, "joint_ok": 0, "route_ok": 0})
    for r, j, ro in zip(rows, joint_ok, route_ok):
        per_scen[r["scenario"]]["n"] += 1
        per_scen[r["scenario"]]["joint_ok"] += j
        per_scen[r["scenario"]]["route_ok"] += ro

    metrics = {
        "split": split, "n_claims": n, "code_sha256": code_fingerprint(),
        "environment": {"python": platform.python_version(), "machine": platform.machine(),
                        "llm_calls": 0, "external_services": [], "vision_model": _vision_status()},
        "decision": {
            "decision_accuracy": round(sum(dec_ok) / n, 3),
            "route_accuracy": round(sum(route_ok) / n, 3),
            "joint_accuracy": round(sum(joint_ok) / n, 3),
            "route_confusion": confusion, "per_route": per_route, "decision_confusion": dec_conf,
            "human_review_rate_pred": round(sum(r["pred_route"] != "automatic" for r in rows) / n, 3),
            "human_review_rate_expected": round(sum(r["exp_route"] != "automatic" for r in rows) / n, 3),
            "automation_rate": round(len(pred_auto) / n, 3),
            "automatic_precision": round(len(auto_correct) / len(pred_auto), 3) if pred_auto else None,
            "unsafe_automatic_count": len(unsafe_auto),
            "safe_deferral_count": len(safe_deferral),
        },
        "citations": {
            "decisions_without_invalid_citation_rate": round(sum(no_invalid) / n, 3),
            "final_decisions_with_valid_evidence_and_clause_rate":
                round(len(decided_with_valid) / len(decided), 3) if decided else None,
            "required_clauses_recall": round(sum(req_ok) / n, 3),
            "required_clauses_recall_when_route_correct":
                round(sum(req_ok_when_route_ok) / len(req_ok_when_route_ok), 3) if req_ok_when_route_ok else None,
        },
        "eligible_amount": {"n": len(elig), "exact_rate": round(len(elig_ok) / len(elig), 3) if elig else None},
        "fraud": {
            "definition": "positif = route fraud_review ; label = scenario de fraude injecte",
            "confusion": {"tp": tp, "fp": fp, "fn": fn, "tn": tn}, **_prf(tp, fp, fn),
            "roc_auc_score": _auc(scores, y),
            "score_positive_mean": round(statistics.mean(pos_scores), 3) if pos_scores else None,
            "score_negative_mean": round(statistics.mean(neg_scores), 3) if neg_scores else None,
            "threshold_sweep_analysis_only": sweep,
        },
        "extraction": ext,
        "operations": {
            "latency_ms_mean": round(statistics.mean(lat), 2), "latency_ms_p50": round(statistics.median(lat), 2),
            "latency_ms_p95": round(p95, 2), "latency_ms_max": round(lat[-1], 2),
            "wall_clock_s": round(wall, 2), "steps": steps, "error_states": dict(err_states),
            "estimated_cost_per_claim_usd": round(mean_s / 3600 * CPU_COST_PER_HOUR, 8),
            "cost_assumption": f"CPU seul, {CPU_COST_PER_HOUR} USD/vCPU-h, 0 appel API payant",
        },
        "per_scenario": {k: {**v, "joint_accuracy": round(v["joint_ok"] / v["n"], 3)}
                         for k, v in sorted(per_scen.items())},
        "confidence_intervals_95": bootstrap_ci(rows),
        "wilson_intervals_95": wilson_table(rows),
        "official_cases": official_cases(),
    }

    (out_dir / "metrics.json").write_text(json.dumps(metrics, indent=2, ensure_ascii=False), encoding="utf-8")
    with (out_dir / "predictions.jsonl").open("w", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps({k: v for k, v in r.items() if k != "trace"}, ensure_ascii=False) + "\n")
    (out_dir / "report.md").write_text(render_report(metrics, rows, joint_ok), encoding="utf-8")
    return metrics


def render_report(m: dict, rows: list[dict], joint_ok: list[bool]) -> str:
    d, c, f, o, e = m["decision"], m["citations"], m["fraud"], m["operations"], m["extraction"]
    ci = m["confidence_intervals_95"]
    L = [f"# Evaluation VeriClaim - split `{m['split']}` ({m['n_claims']} dossiers)", "",
         f"Empreinte du code evalue (SHA-256) : `{m['code_sha256']}`", "",
         "## Synthese avec intervalles de confiance a 95 %", "",
         "Bootstrap percentile (2000 reechantillonnages des dossiers, graine 0). Les intervalles larges "
         "refletent la petite taille de l'echantillon.", "",
         "| Metrique | Valeur | IC 95 % |", "| --- | ---: | ---: |"]
    for k, v in ci.items():
        L.append(f"| {k} | {v['value']} | [{v['ci95'][0]} ; {v['ci95'][1]}] |")
    L += ["", "Intervalles de Wilson (proportions k/n ; recommandes quand il y a 0 erreur, cas ou le bootstrap "
          "donne un intervalle degenere) :", "", "| Metrique | k/n | IC 95 % Wilson |", "| --- | ---: | ---: |"]
    for k, v in m["wilson_intervals_95"].items():
        L.append(f"| {k} | {v['k']}/{v['n']} | {v['ci95'] and '[' + str(v['ci95'][0]) + ' ; ' + str(v['ci95'][1]) + ']'} |")
    L += ["", "## Cas officiels imposes (data/synthetic-dataset)", "",
          "| Dossier | Attendu (decision/route/risque) | Predit | Clauses requises | Conforme |",
          "| --- | --- | --- | --- | :---: |"]
    for oc in m["official_cases"]:
        L.append(f"| {oc['claim_id']} | {oc['expected']} | {oc['predicted']} | {', '.join(oc['required_citations'])} | "
                 f"{'oui' if oc['all_ok'] else 'NON'} |")
    L += ["",
         "## Decision et routage", "",
         "| Metrique | Valeur |", "| --- | ---: |",
         f"| Exactitude de la decision | {_pct(d['decision_accuracy'])} |",
         f"| Exactitude du routage | {_pct(d['route_accuracy'])} |",
         f"| Exactitude conjointe (decision + route) | {_pct(d['joint_accuracy'])} |",
         f"| Taux de revue humaine (predit / attendu) | {_pct(d['human_review_rate_pred'])} / "
         f"{_pct(d['human_review_rate_expected'])} |",
         f"| Taux d'automatisation | {_pct(d['automation_rate'])} |",
         f"| Precision des decisions automatiques | "
         f"{_pct(d['automatic_precision']) if d['automatic_precision'] is not None else 'n/a'} |",
         f"| Decisions automatiques erronees (dangereuses) | {d['unsafe_automatic_count']} |",
         f"| Renvois prudents a un humain (attendu automatique) | {d['safe_deferral_count']} |",
         "", "Matrice de confusion du routage (lignes = attendu, colonnes = predit) :", "",
         "| attendu \\ predit | " + " | ".join(ROUTES) + " |", "| --- |" + " ---: |" * len(ROUTES)]
    for r in ROUTES:
        L.append(f"| {r} | " + " | ".join(str(d["route_confusion"][r][p]) for p in ROUTES) + " |")
    L += ["", "| Route | Precision | Rappel | F1 | Support |", "| --- | ---: | ---: | ---: | ---: |"]
    for r, v in d["per_route"].items():
        L.append(f"| {r} | {v['precision']:.3f} | {v['recall']:.3f} | {v['f1']:.3f} | {v['support']} |")
    L += ["", "## Citations et tracabilite", "",
          f"- Decisions sans citation inexistante : {_pct(c['decisions_without_invalid_citation_rate'])}",
          f"- Decisions finales avec preuve ET clause valides : "
          f"{_pct(c['final_decisions_with_valid_evidence_and_clause_rate'] or 0)}",
          f"- Clauses requises citees (tous dossiers) : {_pct(c['required_clauses_recall'])}",
          f"- Clauses requises citees (route correcte) : {_pct(c['required_clauses_recall_when_route_correct'] or 0)}",
          f"- Montant eligible exact (couverts predits couverts, n={m['eligible_amount']['n']}) : "
          f"{_pct(m['eligible_amount']['exact_rate'] or 0)}",
          "", "## Fraude", "", f"Definition : {f['definition']}.", "",
          f"| TP | FP | FN | TN | Precision | Rappel | F1 | ROC-AUC (score) |",
          "| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
          f"| {f['confusion']['tp']} | {f['confusion']['fp']} | {f['confusion']['fn']} | {f['confusion']['tn']} | "
          f"{f['precision']:.3f} | {f['recall']:.3f} | {f['f1']:.3f} | {f['roc_auc_score']} |", "",
          f"Score moyen : fraude {f['score_positive_mean']} / legitime {f['score_negative_mean']}.", "",
          "Balayage du seuil sur le score (analyse seulement, le seuil 0.5 a ete fixe avant le test) :", "",
          "| Seuil | Precision | Rappel | F1 | Signales |", "| ---: | ---: | ---: | ---: | ---: |"]
    for s in f["threshold_sweep_analysis_only"]:
        L.append(f"| {s['threshold']} | {s['precision']:.3f} | {s['recall']:.3f} | {s['f1']:.3f} | {s['flagged']} |")
    L += ["", "## Extraction par champ", "", "| Champ | Exactitude | n |", "| --- | ---: | ---: |"]
    for k, v in e.items():
        L.append(f"| {k} | {_pct(v['accuracy']) if v['accuracy'] is not None else 'n/a'} | {v['n']} |")
    L += ["", "## Exploitation", "",
          f"- Latence par dossier : moyenne {o['latency_ms_mean']} ms, p50 {o['latency_ms_p50']} ms, "
          f"p95 {o['latency_ms_p95']} ms, max {o['latency_ms_max']} ms",
          f"- Cout estime : {o['estimated_cost_per_claim_usd']} USD / dossier ({o['cost_assumption']})",
          f"- Etats d'erreur emis : {o['error_states']}", "",
          "| Etape | Executions | Taux d'echec | Duree moyenne (ms) |", "| --- | ---: | ---: | ---: |"]
    for k, v in o["steps"].items():
        L.append(f"| {k} | {v['runs']} | {_pct(v['failure_rate'])} | {v['mean_ms']} |")
    L += ["", "## Resultats par scenario", "", "| Scenario | n | Route correcte | Decision + route correctes |",
          "| --- | ---: | ---: | ---: |"]
    for k, v in m["per_scenario"].items():
        L.append(f"| {k} | {v['n']} | {v['route_ok']}/{v['n']} | {v['joint_ok']}/{v['n']} |")
    L += ["", "## Erreurs (toutes)", "",
          "| Dossier | Scenario | Attendu | Predit | Fraude | Cause (extrait) |", "| --- | --- | --- | --- | ---: | --- |"]
    for r, ok in zip(rows, joint_ok):
        if not ok:
            cause = (r["errors"][0] if r["errors"] else r["explanation"]).replace("|", "/")[:140]
            L.append(f"| {r['claim_id']} | {r['scenario']} | {r['exp_decision']}/{r['exp_route']} | "
                     f"{r['pred_decision']}/{r['pred_route']} | {r['fraud_score']:.2f} | {cause} |")
    return "\n".join(L) + "\n"
