"""Demonstration de VeriClaim dans le terminal, en suivant les 5 etapes de SUBMISSION.md.

Usage :
    python scripts/demo.py                          # les 4 dossiers synthetiques
    python scripts/demo.py --claim-id CLM-SYN-003   # un seul dossier
    python scripts/demo.py --claim-id CLM-SYN-001 --degrade

Etapes affichees pour chaque dossier :
1. dossier entrant ;
2. sorties des specialistes (agents) ;
3. EvidenceStore et identifiants de preuves ;
4. decision, citations, score de fraude et coherence ;
5. avec --degrade : cas degrades (sans devis, puis date invalide).
Le projet de lettre termine l'affichage.
"""

import argparse
import copy
import json
import sys
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from vericlaim.models import Decision, EvidenceStore  # noqa: E402
from vericlaim.pipeline import process_claim  # noqa: E402
from vericlaim.validation import validate_claim  # noqa: E402

SYN_DIR = ROOT / "data" / "synthetic-dataset"
CLAIMS_PATH = SYN_DIR / "claims.json"
POLICIES_PATH = SYN_DIR / "policies.json"

LARGEUR = 88
TAILLE_BARRE = 10
CLAIM_MAX = 80

# Extensions considerees comme un devis
DOCUMENT_EXTENSIONS = (".txt", ".pdf")


# ---------------------------------------------------------------------------
# Mise en forme
# ---------------------------------------------------------------------------

def titre(texte: str) -> None:
    print()
    print("=" * LARGEUR)
    print(f" {texte}")
    print("=" * LARGEUR)


def etape(numero: int, texte: str) -> None:
    print()
    print(f"--- {numero}) {texte} " + "-" * max(0, LARGEUR - len(texte) - 8))


def ligne(libelle: str, valeur) -> None:
    print(f"  {libelle:<22} {valeur}")


def paragraphe(texte: str, retrait: int = 4) -> None:
    for morceau in textwrap.wrap(texte, width=LARGEUR - retrait) or [""]:
        print(" " * retrait + morceau)


def couper(texte: str, taille: int) -> str:
    texte = " ".join(str(texte).split())
    return texte if len(texte) <= taille else texte[: taille - 3] + "..."


def barre(score: float) -> str:
    """Barre texte du score de fraude, par exemple [#######---] 0.68."""
    pleins = round(score * TAILLE_BARRE)
    return f"[{'#' * pleins}{'-' * (TAILLE_BARRE - pleins)}] {score:.2f}"


def montant(valeur) -> str:
    return "non renseigne" if valeur is None else f"{valeur:g} EUR"


# ---------------------------------------------------------------------------
# Les 5 etapes
# ---------------------------------------------------------------------------

def afficher_dossier(claim: dict, policies: list) -> None:
    etape(1, "Dossier entrant")
    normalise = validate_claim(claim, SYN_DIR, policies)
    police = normalise.policy or {}
    ligne("Dossier", normalise.claim_id or "non renseigne")
    ligne("Police", police.get("policy_id") or claim.get("policy_id") or "non renseignee")
    ligne("Date du sinistre", normalise.incident_date or "non renseignee")
    ligne("Type", normalise.incident_type or "non renseigne")
    ligne("Description", couper(normalise.description or "non renseignee", 60))
    ligne("Montant declare", montant(normalise.declared_amount_eur))
    if normalise.attachments:
        print("  Pieces jointes :")
        for piece in normalise.attachments:
            etat = "existe" if piece.exists else "MANQUANTE"
            print(f"    - {piece.path.name:<30} {piece.kind:<10} {etat}")
    else:
        ligne("Pieces jointes", "aucune")


def afficher_agents(store: EvidenceStore) -> None:
    etape(2, "Sorties des specialistes")
    print(f"  {'Agent':<36} {'Statut':<18} {'Tentatives':>10} {'Latence':>11}")
    for agent in store.agents:
        print(f"  {couper(agent.agent, 36):<36} {agent.status:<18} {agent.attempts:>10} "
              f"{agent.latency_ms:>8.1f} ms")
        if agent.message:
            paragraphe(f"-> {agent.message}", retrait=6)


def afficher_store(store: EvidenceStore, decision: Decision) -> None:
    etape(3, "EvidenceStore")
    citees = set(decision.citations)
    # Une clause citee (C-0X) est portee par une preuve contrat
    for preuve in store.by_source("contract"):
        if preuve.attributes.get("clause_id") in citees:
            citees.add(preuve.evidence_id)

    print(f"  {'evidence_id':<30} {'source_type':<12} {'conf.':>5}  claim")
    for preuve in store.evidences:
        marque = " [CITEE]" if preuve.evidence_id in citees else ""
        print(f"  {preuve.evidence_id:<30} {preuve.source_type:<12} {preuve.confidence:>5.2f}  "
              f"{couper(preuve.claim, CLAIM_MAX)}{marque}")
    print(f"  {len(store.evidences)} preuve(s), dont {len(citees & {e.evidence_id for e in store.evidences})} citee(s).")


def afficher_decision(store: EvidenceStore, decision: Decision) -> None:
    etape(4, "Decision")
    ligne("Decision", decision.decision)
    ligne("Route", decision.route)
    ligne("Montant eligible", montant(decision.eligible_amount_eur))
    ligne("Confiance", f"{decision.confidence:.2f}")
    ligne("Citations", ", ".join(decision.citations) or "aucune")
    print("  Explication :")
    paragraphe(decision.explanation)

    print()
    ligne("Score de fraude", f"{barre(decision.fraud_score)}  (niveau : {decision.fraud_risk})")
    if decision.fraud_signals:
        for signal in decision.fraud_signals:
            print(f"    - {signal.code:<32} poids {signal.weight:.2f}  preuves : {', '.join(signal.evidence_ids)}")
    else:
        print("    - aucun signal detecte")
    # Signaux textuels sans poids, par exemple une evaluation sans objet
    for texte in store.fraud.signals:
        if texte.startswith("NOT_APPLICABLE"):
            paragraphe(f"* {texte}")

    print()
    ligne("Coherence", store.consistency.status)
    for issue in store.consistency.issues:
        paragraphe(f"- {issue}")

    if decision.errors:
        ligne("Etats d'erreur", ", ".join(e.split(":")[0] for e in decision.errors))

    print()
    print("  Rappel : un signal n'est pas une preuve de fraude. Un score eleve declenche une")
    print("  revue par un gestionnaire, jamais une accusation (clause C-04).")


def sans_devis(claim: dict) -> dict:
    degrade = copy.deepcopy(claim)
    degrade["attachments"] = [
        a for a in degrade.get("attachments", [])
        if not str(a).lower().endswith(DOCUMENT_EXTENSIONS)
    ]
    return degrade


def date_invalide(claim: dict) -> dict:
    degrade = copy.deepcopy(claim)
    if isinstance(degrade.get("incident"), dict):
        degrade["incident"]["date"] = "2026-13-45"
    else:
        degrade["incident_date"] = "2026-13-45"
    return degrade


def afficher_degrades(claim: dict, policies: list, decision: Decision) -> None:
    etape(5, "Cas degrades")
    cas = [
        ("Sans devis de reparation", sans_devis(claim),
         "une piece manquante ne prouve pas une fraude : revue humaine attendue (clause C-03)."),
        ("Date du sinistre invalide (2026-13-45)", date_invalide(claim),
         "dossier invalide : revue humaine attendue, confiance plafonnee a 0.3."),
    ]
    print(f"  Reference : decision {decision.decision}, route {decision.route}, "
          f"confiance {decision.confidence:.2f}")
    for nom, dossier, attendu in cas:
        nouvelle, _ = process_claim(dossier, SYN_DIR, policies)
        print()
        print(f"  > {nom}")
        paragraphe(f"Attendu : {attendu}", retrait=6)
        ligne("  Decision / route", f"{nouvelle.decision} / {nouvelle.route}")
        ligne("  Confiance", f"{nouvelle.confidence:.2f}")
        paragraphe(f"Explication : {couper(nouvelle.explanation, 200)}", retrait=6)
        print("    Erreurs :")
        for erreur in nouvelle.errors or ["aucune"]:
            paragraphe(f"- {erreur}", retrait=6)


def afficher_lettre(decision: Decision) -> None:
    print()
    print("--- Projet de lettre " + "-" * (LARGEUR - 21))
    for texte in decision.letter_draft.splitlines():
        paragraphe(texte) if texte else print()


# ---------------------------------------------------------------------------
# Point d'entree
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(description="Demonstration de VeriClaim dans le terminal.")
    parser.add_argument("--claim-id", help="dossier a presenter (par defaut : les 4 dossiers synthetiques)")
    parser.add_argument("--degrade", action="store_true",
                        help="rejoue le dossier sans devis puis avec une date invalide")
    args = parser.parse_args()

    # Affichage correct sous Windows
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    claims = json.loads(CLAIMS_PATH.read_text(encoding="utf-8"))
    policies = json.loads(POLICIES_PATH.read_text(encoding="utf-8"))
    if args.claim_id:
        claims = [c for c in claims if c.get("claim_id") == args.claim_id]
        if not claims:
            sys.exit(f"Dossier introuvable : {args.claim_id}")

    for claim in claims:
        titre(f"VeriClaim - dossier {claim.get('claim_id')}")
        decision, store = process_claim(claim, SYN_DIR, policies)
        afficher_dossier(claim, policies)
        afficher_agents(store)
        afficher_store(store, decision)
        afficher_decision(store, decision)
        if args.degrade:
            afficher_degrades(claim, policies, decision)
        afficher_lettre(decision)


if __name__ == "__main__":
    main()
