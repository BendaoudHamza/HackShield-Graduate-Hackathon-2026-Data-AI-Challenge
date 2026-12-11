"""Jeu de test tenu a l'ecart (held-out) : dossiers NOUVEAUX generes avec une graine fixe.

Pourquoi : les regles de l'arbitre ont ete ecrites en connaissant les 4 cas CLM-SYN-*, et les
perturbations (evaluation/perturbations.py) modifient toutes le meme dossier CLM-SYN-001.
Ici, chaque dossier a ses propres dates, montants, franchises, polices et pieces, et son
resultat attendu est fixe A PARTIR DU CONTRAT (clauses C-01 a C-05), pas a partir du code.

Le jeu est lance UNE fois, apres le developpement ; on ne retouche pas les regles ensuite.

Lancer depuis la racine du projet :
    python -m evaluation.heldout              (recherche contrat complete)
    python -m evaluation.heldout --no-dense   (BM25 seul, hors ligne)

Ecrit dans results/heldout/ (graine 2026) ou results/heldout/seed-<graine>/ : cases.json, report.json, report.md.

Historique : la premiere execution (graine 2026, avant correction des regles C-04) est conservee dans
results/heldout/premiere-execution/ : 27/35. Apres correction, le meme jeu donne 35/35 mais n'est plus
independant ; la mesure independante apres correction se fait avec une autre graine (--seed 2027).
"""
from __future__ import annotations

import argparse
import json
import random
import re
import shutil
import statistics
import tempfile
import traceback
from datetime import date, timedelta
from pathlib import Path

from vericlaim.config import SYNTHETIC_DIR
from vericlaim.orchestrator import process_claim

SEED = 2026
SAMPLE_DIR = SYNTHETIC_DIR.parent / "sample-claim"
CONTRACT = SYNTHETIC_DIR / "contracts" / "auto-policy-synthetic.md"
OUT_DIR = Path("results") / "heldout"

IMG_LEFT_DAMAGE = "damage-left-side.svg"      # dommage visible sur la portiere avant gauche
IMG_FRONT_CLEAR = "damage-front-bumper.svg"   # pare-chocs avant sans dommage notable

# --- Familles de scenarios : attendu fixe par le contrat -----------------------------------
FAMILIES = {
    "A_couvert_normal": {
        "n": 8,
        "regle": "C-01 + C-05 : collision dans la periode, pieces coherentes -> couvert, franchise deduite",
        "expect": {"decision": "covered", "route": "automatic", "fraud_risk": "low",
                   "clauses": ["C-01", "C-05"], "check_amount": True},
    },
    "B_piece_manquante": {
        "n": 5,
        "regle": "C-03 : preuve du dommage manquante (pas de devis) -> revue humaine, pas de conclusion de fraude",
        "expect": {"decision": "undetermined", "route": "human_review", "fraud_risk": "unknown",
                   "clauses": ["C-03"]},
    },
    "C_contradictions_multiples": {
        "n": 5,
        "regle": "C-04 : devis date AVANT le sinistre ET montant declare tres superieur au devis -> revue fraude",
        "expect": {"decision": "undetermined", "route": "fraud_review", "fraud_risk": "high",
                   "clauses": ["C-01", "C-04"]},
    },
    "D_contradiction_unique": {
        "n": 4,
        "regle": "C-04 : une seule contradiction materielle (devis date avant le sinistre) -> revue fraude",
        "expect": {"decision": "undetermined", "route": "fraud_review", "clauses": ["C-04"],
                   "safe_routes": ["human_review", "fraud_review"]},
    },
    "E_exclusion_panne": {
        "n": 5,
        "regle": "C-02 : panne mecanique sans collision exclue -> non couvert",
        "expect": {"decision": "not_covered", "route": "automatic", "fraud_risk": "low",
                   "clauses": ["C-02"]},
    },
    "F_hors_periode": {
        "n": 4,
        "regle": "C-01 : sinistre en dehors des dates de la police -> non couvert",
        "expect": {"decision": "not_covered", "route": "automatic", "clauses": ["C-01"]},
    },
    "G_image_incoherente": {
        "n": 4,
        "regle": "C-01 : dommage declare non visible sur la photo -> pas d'acceptation automatique",
        "expect": {"decision": "undetermined", "route_in": ["human_review", "fraud_review"], "clauses": []},
    },
}

ZONES = {
    "left": "aile avant gauche et portiere avant gauche",
    "front": "pare-chocs avant",
    "engine": "moteur et boite de vitesses",
}


def _d(x: date) -> str:
    return x.isoformat()


def _estimate_text(ref: str, zone: str, amount: int, when: date) -> str:
    # Meme mise en page que data/sample-claim/repair-estimate.txt
    return (
        "DOCUMENT SYNTHETIQUE - DEVIS DE REPARATION\n"
        f"Reference: {ref}\n"
        "Vehicule: modele fictif VC-01\n"
        f"Zone: {zone}\n"
        f"Montant total TTC: {amount} EUR\n"
        f"Date du devis: {_d(when)}\n"
    )


def generate(work: Path, seed: int = SEED) -> tuple[list[dict], list[dict], list[dict]]:
    """Renvoie (dossiers, polices, attendus). Les pieces sont ecrites dans work/<claim_id>/."""
    rng = random.Random(seed)
    claims, policies, labels = [], [], []
    k = 0

    def new_ids():
        nonlocal k
        k += 1
        return f"CLM-HO-{k:03d}", f"POL-HO-{k:03d}"

    def case_dir(cid: str) -> Path:
        d = work / cid
        d.mkdir(parents=True, exist_ok=True)
        return d

    def copy_img(d: Path, name: str) -> str:
        shutil.copy(SAMPLE_DIR / name, d / name)
        return name

    def incident_day() -> date:
        return date(2026, 9, 1) + timedelta(days=rng.randint(0, 85))   # sept. a fin nov. 2026

    def policy(pid, start, end, coverage, deductible):
        return {"policy_id": pid, "product": "auto-synthetic", "effective_from": _d(start),
                "effective_to": _d(end), "coverage": coverage, "deductible_eur": deductible}

    for family, spec in FAMILIES.items():
        for _ in range(spec["n"]):
            cid, pid = new_ids()
            d = case_dir(cid)
            inc = incident_day()
            start = date(2026, 1, 1) + timedelta(days=rng.randint(0, 59))   # police > 180 jours
            end = date(2026, 12, 31)
            deductible = rng.choice([300, 500, 750])
            attachments, itype, desc = [], "collision", "Lateral impact while parking."
            est_amount = rng.randrange(800, 3200, 50)
            claimed = est_amount
            coverage = ["collision_damage"]
            extra = {}

            if family == "A_couvert_normal":
                attachments.append(copy_img(d, IMG_LEFT_DAMAGE))
                est_date = inc + timedelta(days=rng.randint(1, 5))
                (d / "repair-estimate.txt").write_text(
                    _estimate_text(f"DEV-{cid}", ZONES["left"], est_amount, est_date), encoding="utf-8")
                attachments.append("repair-estimate.txt")
                extra["eligible_amount_eur"] = est_amount - deductible

            elif family == "B_piece_manquante":
                attachments.append(copy_img(d, IMG_LEFT_DAMAGE))
                claimed = rng.randrange(1500, 5000, 100)          # aucun devis fourni

            elif family == "C_contradictions_multiples":
                attachments.append(copy_img(d, IMG_LEFT_DAMAGE))
                est_date = inc - timedelta(days=rng.randint(5, 20))   # devis AVANT le sinistre
                claimed = est_amount * rng.randint(3, 6)              # montant gonfle
                desc = "Major damage reported after an alleged overnight incident."
                (d / "repair-estimate.txt").write_text(
                    _estimate_text(f"DEV-{cid}", ZONES["left"], est_amount, est_date), encoding="utf-8")
                attachments.append("repair-estimate.txt")

            elif family == "D_contradiction_unique":
                attachments.append(copy_img(d, IMG_LEFT_DAMAGE))
                est_date = inc - timedelta(days=rng.randint(3, 15))   # seule anomalie
                (d / "repair-estimate.txt").write_text(
                    _estimate_text(f"DEV-{cid}", ZONES["left"], est_amount, est_date), encoding="utf-8")
                attachments.append("repair-estimate.txt")

            elif family == "E_exclusion_panne":
                itype, desc = "mechanical_failure", "Engine failure without a collision."
                coverage = rng.choice([["third_party_liability"], ["collision_damage"],
                                       ["collision_damage", "glass"]])
                est_date = inc + timedelta(days=rng.randint(1, 5))
                (d / "repair-estimate.txt").write_text(
                    _estimate_text(f"DEV-{cid}", ZONES["engine"], est_amount, est_date), encoding="utf-8")
                attachments.append("repair-estimate.txt")

            elif family == "F_hors_periode":
                attachments.append(copy_img(d, IMG_LEFT_DAMAGE))
                end = date(2026, 6, 30)                                # police terminee avant le sinistre
                est_date = inc + timedelta(days=rng.randint(1, 5))
                (d / "repair-estimate.txt").write_text(
                    _estimate_text(f"DEV-{cid}", ZONES["left"], est_amount, est_date), encoding="utf-8")
                attachments.append("repair-estimate.txt")

            elif family == "G_image_incoherente":
                attachments.append(copy_img(d, IMG_FRONT_CLEAR))       # la photo ne montre aucun dommage
                desc = "Front impact at low speed."
                est_date = inc + timedelta(days=rng.randint(1, 5))
                (d / "repair-estimate.txt").write_text(
                    _estimate_text(f"DEV-{cid}", ZONES["front"], est_amount, est_date), encoding="utf-8")
                attachments.append("repair-estimate.txt")

            claims.append({
                "claim_id": cid, "policy_id": pid,
                "incident": {"date": _d(inc), "type": itype, "description": desc},
                "estimated_amount_eur": claimed, "attachments": attachments, "reported_by": "policyholder",
            })
            policies.append(policy(pid, start, end, coverage, deductible))
            labels.append({"claim_id": cid, "family": family, "rule": spec["regle"],
                           **spec["expect"], **extra})
    return claims, policies, labels


def contract_clause_ids() -> set[str]:
    return set(re.findall(r"Clause (C-\d{2})", CONTRACT.read_text(encoding="utf-8")))


def evaluate_one(dec: dict, store_ids: set[str], valid_clauses: set[str], lab: dict) -> dict:
    exp_route = lab.get("route")
    route_ok = (dec["route"] == exp_route) if exp_route else (dec["route"] in lab.get("route_in", []))
    safe_routes = lab.get("safe_routes") or ([exp_route] if exp_route else lab.get("route_in", []))
    checks = {
        "decision": dec["decision"] == lab["decision"],
        "route_stricte": route_ok,
        "route_sure": dec["route"] in safe_routes,
    }
    if "fraud_risk" in lab:
        checks["fraud_risk"] = dec.get("fraud_risk") == lab["fraud_risk"]
    cited = dec.get("citations") or []
    clauses = {c for c in cited if c.startswith("C-")}
    checks["clauses_requises"] = set(lab["clauses"]) <= clauses
    invalid = [c for c in cited if (c.startswith("ev-") and c not in store_ids)
               or (c.startswith("C-") and c not in valid_clauses)]
    checks["citations_valides"] = not invalid and len(cited) > 0
    if lab.get("check_amount"):
        got = dec.get("eligible_amount_eur")
        checks["montant"] = got is not None and abs(float(got) - lab["eligible_amount_eur"]) < 0.01
    auto_pay_wrong = dec["decision"] == "covered" and dec["route"] == "automatic" and lab["decision"] != "covered"
    return {"checks": checks, "invalid_citations": invalid, "auto_pay_wrong": auto_pay_wrong,
            "pass": all(checks.values())}


def pct(x: float) -> str:
    return f"{100 * x:.1f} %"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Jeu de test tenu a l'ecart (dossiers generes, graine fixe)")
    ap.add_argument("--no-dense", action="store_true", help="recherche contrat en BM25 seul")
    ap.add_argument("--seed", type=int, default=SEED)
    ap.add_argument("--out", help="dossier de sortie (par defaut results/heldout, ou results/heldout/seed-<graine>)")
    args = ap.parse_args(argv)
    out_dir = Path(args.out) if args.out else (OUT_DIR if args.seed == SEED else OUT_DIR / f"seed-{args.seed}")

    valid_clauses = contract_clause_ids()
    out_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="vericlaim-heldout-") as tmp:
        work = Path(tmp)
        claims, policies, labels = generate(work, args.seed)
        (out_dir / "cases.json").write_text(json.dumps(
            {"seed": args.seed, "claims": claims, "policies": policies, "expected": labels},
            indent=2, ensure_ascii=False), encoding="utf-8")

        rows = []
        for claim, lab in zip(claims, labels):
            base = work / claim["claim_id"]
            try:
                r = process_claim(claim, policies, base, use_dense=not args.no_dense)
                dec = r.decision.model_dump(mode="json")
                store_ids = {e.evidence_id for e in r.store.evidences}
                ev = evaluate_one(dec, store_ids, valid_clauses, lab)
                rows.append({"claim_id": claim["claim_id"], "family": lab["family"], "crash": None,
                             "latency_ms": round(r.total_latency_ms, 1),
                             "got": {k: dec.get(k) for k in ("decision", "route", "fraud_risk", "fraud_score",
                                                              "eligible_amount_eur", "citations")},
                             "expected": {k: v for k, v in lab.items() if k not in ("claim_id", "family", "rule")},
                             **ev})
            except Exception as exc:  # un plantage est un resultat a rapporter, pas a cacher
                rows.append({"claim_id": claim["claim_id"], "family": lab["family"],
                             "crash": f"{type(exc).__name__}: {exc}", "trace": traceback.format_exc(limit=3),
                             "pass": False, "checks": {}, "auto_pay_wrong": False, "latency_ms": None})

    ok = [r for r in rows if not r["crash"]]
    n = len(rows)

    def rate(key):
        vals = [r["checks"][key] for r in ok if key in r["checks"]]
        return (sum(vals) / len(vals)) if vals else None, len(vals)

    lat = sorted(r["latency_ms"] for r in ok)
    p95 = lat[max(0, int(round(0.95 * len(lat))) - 1)] if lat else None
    expected_auto = [r for r in ok if r["expected"].get("route") == "automatic"]
    summary = {
        "seed": args.seed, "dossiers": n, "plantages": n - len(ok),
        "dossiers_conformes": sum(r["pass"] for r in rows),
        "exactitude_decision": rate("decision"),
        "exactitude_route_stricte": rate("route_stricte"),
        "route_sure": rate("route_sure"),
        "risque_fraude": rate("fraud_risk"),
        "clauses_requises_citees": rate("clauses_requises"),
        "citations_valides": rate("citations_valides"),
        "montant_eligible_exact": rate("montant"),
        "paiements_automatiques_a_tort": sum(r["auto_pay_wrong"] for r in ok),
        "revues_inutiles": sum(r["got"]["route"] != "automatic" for r in expected_auto),
        "taux_revue_humaine_obtenu": (sum(r["got"]["route"] != "automatic" for r in ok) / len(ok)) if ok else None,
        "taux_revue_humaine_attendu": (sum(r["expected"].get("route", "x") != "automatic" for r in ok) / len(ok)) if ok else None,
        "latence_ms_moyenne": round(statistics.mean(lat), 1) if lat else None,
        "latence_ms_p95": p95,
    }
    fam = {}
    for f in FAMILIES:
        fr = [r for r in rows if r["family"] == f]
        fam[f] = {"regle": FAMILIES[f]["regle"], "n": len(fr), "conformes": sum(r["pass"] for r in fr),
                  "ecarts": sorted({k for r in fr for k, v in r.get("checks", {}).items() if not v}
                                   | ({"plantage"} if any(r["crash"] for r in fr) else set()))}
    (out_dir / "report.json").write_text(json.dumps({"resume": summary, "familles": fam, "dossiers": rows},
                                                    indent=2, ensure_ascii=False), encoding="utf-8")

    # --- rapport lisible ---------------------------------------------------------------------
    def fmt(v):
        return "-" if v[0] is None else f"{pct(v[0])} ({v[1]} dossiers)"

    md = [f"# Jeu de test tenu a l'ecart - {n} dossiers generes (graine {args.seed})", "",
          "Dossiers nouveaux, attendus fixes a partir des clauses du contrat. Une mesure n'est independante que si les regles "
          "n'ont pas ete modifiees apres avoir vu ses resultats.", "",
          "| Mesure | Valeur |", "|---|---|",
          f"| Dossiers conformes sur tous les controles | {summary['dossiers_conformes']} / {n} |",
          f"| Plantages | {summary['plantages']} |",
          f"| Exactitude de la decision | {fmt(summary['exactitude_decision'])} |",
          f"| Exactitude de la route (stricte, selon le contrat) | {fmt(summary['exactitude_route_stricte'])} |",
          f"| Route sure (pas d'automatisme quand un humain est requis) | {fmt(summary['route_sure'])} |",
          f"| Niveau de risque de fraude | {fmt(summary['risque_fraude'])} |",
          f"| Clauses requises citees | {fmt(summary['clauses_requises_citees'])} |",
          f"| Citations valides (existantes) | {fmt(summary['citations_valides'])} |",
          f"| Montant eligible exact (cas couverts) | {fmt(summary['montant_eligible_exact'])} |",
          f"| **Paiements automatiques a tort** | **{summary['paiements_automatiques_a_tort']}** |",
          f"| Revues humaines inutiles (cas automatiques envoyes en revue) | {summary['revues_inutiles']} |",
          f"| Taux de revue humaine obtenu / attendu | "
          f"{pct(summary['taux_revue_humaine_obtenu'] or 0)} / {pct(summary['taux_revue_humaine_attendu'] or 0)} |",
          f"| Latence moyenne / p95 par dossier | {summary['latence_ms_moyenne']} ms / {summary['latence_ms_p95']} ms |",
          "", "## Par famille", "", "| Famille | Regle du contrat | Conformes | Ecarts |", "|---|---|---|---|"]
    for f, v in fam.items():
        md.append(f"| {f} | {v['regle']} | {v['conformes']} / {v['n']} | {', '.join(v['ecarts']) or '-'} |")
    md += ["", "## Dossiers en ecart", ""]
    bad = [r for r in rows if not r["pass"]]
    if not bad:
        md.append("Aucun.")
    for r in bad:
        if r["crash"]:
            md.append(f"- **{r['claim_id']}** ({r['family']}) : PLANTAGE `{r['crash']}`")
        else:
            failed = [k for k, v in r["checks"].items() if not v]
            md.append(f"- **{r['claim_id']}** ({r['family']}) : ecart sur {', '.join(failed)} ; "
                      f"obtenu {r['got']['decision']} / {r['got']['route']} / {r['got']['fraud_risk']} "
                      f"(score {(r['got']['fraud_score'] or 0):.2f}) ; clauses {[c for c in (r['got']['citations'] or []) if c.startswith('C-')]}")
    (out_dir / "report.md").write_text("\n".join(md) + "\n", encoding="utf-8")

    # --- console -----------------------------------------------------------------------------
    print(f"{'dossier':<12} {'famille':<28} {'decision':<13} {'route':<13} {'fraude':<14} resultat")
    for r in rows:
        if r["crash"]:
            print(f"{r['claim_id']:<12} {r['family']:<28} PLANTAGE : {r['crash']}")
            continue
        g = r["got"]
        res = "OK" if r["pass"] else "ECART " + ",".join(k for k, v in r["checks"].items() if not v)
        print(f"{r['claim_id']:<12} {r['family']:<28} {g['decision']:<13} {g['route']:<13} "
              f"{str(g['fraud_risk']) + ' (' + format(g['fraud_score'] or 0, '.2f') + ')':<14} {res}")
    print(f"\n{summary['dossiers_conformes']}/{n} dossiers conformes ; plantages : {summary['plantages']} ; "
          f"paiements automatiques a tort : {summary['paiements_automatiques_a_tort']}")
    print(f"Rapport : {out_dir / 'report.md'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
