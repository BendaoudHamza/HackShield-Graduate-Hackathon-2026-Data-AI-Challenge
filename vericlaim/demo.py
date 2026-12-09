"""Demonstration de soutenance (SUBMISSION.md, "Format de demonstration") en ligne de commande.

  python -m vericlaim demo

1. dossier normal (CLM-SYN-001)        -> accepte, montant eligible, citations
2. dossier suspect (CLM-SYN-003)       -> revue fraude, signaux cites, pas d'accusation
3. dossier incomplet (CLM-SYN-002)     -> revue humaine, aucune conclusion inventee
4. cas degrade (piece illisible + date modifiee) -> etat d'erreur explicite
5. citation inventee                   -> decision rejetee par le validateur
6. arbitre aveugle                     -> meme decision sans les pieces brutes
"""

from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path

from . import arbiter, validator
from .models import ClaimResult, Reason
from .orchestrator import ROOT, Pipeline

DATASET = ROOT / "data" / "synthetic-dataset"
SAMPLE = ROOT / "data" / "sample-claim"
W = 92


def _h(title: str) -> None:
    print("\n" + "=" * W + f"\n {title}\n" + "=" * W)


def show(res: ClaimResult, store_rows: int = 99) -> None:
    d, st = res.decision, res.evidence_store
    print(f" DECISION : {d.decision.upper()}   ROUTE : {d.route}   statut : {d.status}")
    print(f" FRAUDE   : score {d.fraud_score:.2f} ({d.fraud_risk})   confiance : {d.confidence:.2f}   "
          f"duree : {res.total_ms:.0f} ms")
    if d.eligible_amount_eur is not None:
        print(f" MONTANT ELIGIBLE : {d.eligible_amount_eur:g} EUR")
    print(f" EXPLICATION : {d.explanation}")
    print(" JUSTIFICATION (chaque affirmation cite ses preuves) :")
    for r in d.reasons:
        print(f"   - {r.text}")
        for c in r.citations:
            ev = st.get(c) if st else None
            clause = next((x for x in res.retrieved_clauses if x.clause_id == c), None)
            if ev:
                print(f"       [{c}] {ev.claim}  (conf. {ev.confidence:.2f}, source {ev.source_ref})")
            elif clause:
                print(f"       [{c}] clause \"{clause.title}\" (score de recherche {clause.score:.2f})")
            else:
                print(f"       [{c}]")
    if st and st.fraud.detailed_signals:
        print(" SIGNAUX DE FRAUDE (indices a verifier, pas des preuves) :")
        for s in st.fraud.detailed_signals:
            print(f"   * {s.code} (poids {s.weight}) : {s.description}")
    if st:
        print(f" COHERENCE : {st.consistency.status}   controles : "
              + ", ".join(f"{k}={v}" for k, v in st.consistency.checks.items()))
    errs = [e for e in d.errors if e.state.value != "needs_human_review"]
    if errs:
        print(" ETATS D'ERREUR :")
        for e in errs:
            print(f"   ! {e.state.value} @{e.step} : {e.message}")
    if st and store_rows:
        print(f" EVIDENCESTORE ({len(st.evidences)} preuves) :")
        for ev in st.evidences[:store_rows]:
            print(f"   {ev.evidence_id:<34} {ev.source_type:<8} {ev.confidence:.2f}")


def main() -> int:
    pipe = Pipeline()

    _h("1. DOSSIER NORMAL - CLM-SYN-001 (collision, dossier complet)")
    res = pipe.run_file(DATASET / "claims.json", "CLM-SYN-001")
    show(res)
    print("\n PROJET DE LETTRE :\n   " + res.decision.letter.replace("\n", "\n   "))

    _h("2. DOSSIER SUSPECT - CLM-SYN-003 (contradictions date / montant / gravite)")
    show(pipe.run_file(DATASET / "claims.json", "CLM-SYN-003"), store_rows=0)

    _h("3. DOSSIER INCOMPLET - CLM-SYN-002 (devis manquant)")
    show(pipe.run_file(DATASET / "claims.json", "CLM-SYN-002"), store_rows=0)

    _h("4. CAS DEGRADE - photo illisible + date de sinistre modifiee apres le devis")
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        for f in ("damage-left-side.svg", "repair-estimate.txt"):
            shutil.copy(SAMPLE / f, tmp / f)
        (tmp / "photo.jpg").write_bytes(b"\xff\xd8 fichier corrompu")
        claim = json.loads((DATASET / "claims.json").read_text("utf-8"))[0]
        claim.update(claim_id="CLM-DEMO-DEGRADE",
                     attachments=["photo.jpg", "damage-left-side.svg", "repair-estimate.txt"])
        claim["incident"]["date"] = "2026-11-30"  # posterieure au devis du 18/11
        (tmp / "claim.json").write_text(json.dumps(claim), encoding="utf-8")
        show(pipe.run_file(tmp / "claim.json"), store_rows=0)

    _h("5. CITATION INVENTEE - le validateur rejette la decision")
    res = pipe.run_file(DATASET / "claims.json", "CLM-SYN-001")
    forged = res.decision.model_copy(update={
        "citations": res.decision.citations + ["ev-image-inventee"],
        "reasons": res.decision.reasons + [Reason(text="Affirmation sans preuve reelle",
                                                  citations=["ev-image-inventee"])]})
    out = validator.enforce(forged, res.evidence_store, pipe.retriever.ids())
    print(f" Decision forgee : {forged.decision}/{forged.route}, cite 'ev-image-inventee' (absente de l'EvidenceStore)")
    print(f" Apres validateur : {out.decision}/{out.route}, statut = {out.status}")
    print(f" Raison : {out.explanation}")

    _h("6. ARBITRE AVEUGLE - decision recalculee sans aucune piece brute")
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        for f in ("damage-left-side.svg", "repair-estimate.txt"):
            shutil.copy(SAMPLE / f, tmp / f)
        claim = json.loads((DATASET / "claims.json").read_text("utf-8"))[0]
        claim["attachments"] = ["damage-left-side.svg", "repair-estimate.txt"]
        (tmp / "claim.json").write_text(json.dumps(claim), encoding="utf-8")
        res = pipe.run_file(tmp / "claim.json")
    print(" Pieces brutes supprimees du disque.")
    again = arbiter.decide(res.evidence_store, pipe.retriever.retrieve_all(), [])
    same = (again.decision, again.route, again.citations) == (res.decision.decision, res.decision.route,
                                                              res.decision.citations)
    print(f" Decision initiale : {res.decision.decision}/{res.decision.route}")
    print(f" Decision de l'arbitre sans pieces : {again.decision}/{again.route}  -> identique : {same}")
    print()
    return 0
