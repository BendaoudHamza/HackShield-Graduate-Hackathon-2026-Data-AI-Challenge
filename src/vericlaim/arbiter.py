"""Blind arbiter (owner: AI). Deterministic rules over the EvidenceStore ONLY.

decide(store, clauses) has no access to raw files: its signature is the proof.
Priority: exclusion > fraud/contradiction > missing evidence > period > covered.
"""
from __future__ import annotations

from datetime import date

from .contract import ClauseIndex
from .schemas import Decision, EvidenceStore

EXCLUDED_TYPES = {"mechanical_failure"}


def exclusion_clause(store: EvidenceStore) -> str | None:
    """Returns the exclusion clause id if the declared incident is excluded, else None."""
    if store.attr("ev-form-incident-type", "incident_type") in EXCLUDED_TYPES:
        return "C-02"
    return None


def _conf(store: EvidenceStore, cited: list[str]) -> float:
    vals = [e.confidence for cid in cited if (e := store.get(cid))]
    return round(min(vals), 2) if vals else 0.5


def _base(store: EvidenceStore) -> dict:
    return dict(claim_id=store.claim_id, fraud_score=store.fraud.score, fraud_level=store.fraud.level,
                fraud_signals=list(store.fraud.signals))


def decide(store: EvidenceStore, clauses: ClauseIndex) -> Decision:
    base = _base(store)
    inc_type = store.attr("ev-form-incident-type", "incident_type")

    # 1. Contractual exclusion
    if (clause := exclusion_clause(store)):
        cited = ["ev-form-incident-type", clause]
        return Decision(**base, decision="not_covered", route="automatic", citations=cited,
                        confidence=_conf(store, cited), needs_human_review=False,
                        explanation=f"Sinistre de type '{inc_type}' exclu de la garantie collision (clause {clause}). "
                                    "Aucun paiement.")
    coverage = store.attr("ev-policy-coverage", "coverage", [])
    if "collision_damage" not in coverage:
        cited = ["ev-policy-coverage", "ev-form-incident-type", "C-01"]
        return Decision(**base, decision="not_covered", route="automatic", citations=cited,
                        confidence=_conf(store, cited), needs_human_review=False,
                        explanation="La police ne comporte pas la garantie collision_damage (clause C-01).")

    # 2. Contradictions / high fraud risk -> fraud review (never an accusation)
    if store.fraud.level in ("high", "medium") or store.consistency.status == "inconsistent":
        ev_ids = sorted({i for d in store.consistency.details for i in d.evidence_ids if i in store.ids()})
        cited = ev_ids + ["C-01", "C-04"]
        return Decision(**base, decision="undetermined", route="fraud_review", citations=cited,
                        confidence=0.5, needs_human_review=True,
                        explanation="Contradictions materielles entre les pieces (clause C-04). Ce signal n'est pas "
                                    "une preuve de fraude : le dossier est transmis a un gestionnaire.",
                        what_would_change=["Une justification des ecarts de date et de montant par l'assure, "
                                           "ou un devis coherent, permettrait de rouvrir le traitement automatique."])

    # 3. Missing / unusable / non-probative evidence -> human review (C-03)
    problems = [e for e in store.evidences if e.attributes.get("missing") or e.attributes.get("error")]
    soft = [d for d in store.consistency.details if d.code in ("IMAGE_NO_DAMAGE", "DATE_YEAR_TYPO")]
    no_damage = [i for d in soft for i in d.evidence_ids]
    if problems or soft:
        cited = [e.evidence_id for e in problems] + [i for i in dict.fromkeys(no_damage) if i in store.ids()] + ["C-03"]
        asks = [f"Fournir la piece concernee ({e.evidence_id}) permettrait une decision automatique si le reste "
                "du dossier est coherent." for e in problems]
        if any(d.code == "IMAGE_NO_DAMAGE" for d in soft):
            asks.append("Fournir une photo montrant le dommage declare permettrait une decision automatique.")
        if any(d.code == "DATE_YEAR_TYPO" for d in soft):
            asks.append("Confirmer la date du devis (annee probablement erronee) permettrait une decision automatique.")
        return Decision(**base, decision="undetermined", route="human_review", citations=cited,
                        confidence=0.5, needs_human_review=True,
                        explanation="Piece manquante, inutilisable, ambigue ou ne montrant pas le dommage declare (clause C-03). "
                                    "Une piece absente ne prouve pas une fraude : revue humaine requise.",
                        what_would_change=asks)

    # 4. Policy period
    inc = date.fromisoformat(store.attr("ev-form-incident-date", "incident_date"))
    start = date.fromisoformat(store.attr("ev-policy-period", "effective_from"))
    end = date.fromisoformat(store.attr("ev-policy-period", "effective_to"))
    if not (start <= inc <= end):
        cited = ["ev-form-incident-date", "ev-policy-period", "C-01"]
        return Decision(**base, decision="not_covered", route="automatic", citations=cited,
                        confidence=_conf(store, cited), needs_human_review=False,
                        explanation="Sinistre survenu hors de la periode de validite de la police (clause C-01).")

    # 5. Covered: eligible amount = estimate - deductible (C-05)
    amount = store.attr("ev-pdf-estimate-amount", "amount_eur")
    deductible = store.attr("ev-policy-deductible", "deductible_eur", 0.0)
    eligible = max(0.0, amount - deductible)
    img = [e.evidence_id for e in store.evidences
           if e.source_type == "image" and e.attributes.get("severity") not in (None, "none", "unknown")]
    cited = ["ev-form-incident-date", "ev-pdf-estimate-amount", "ev-policy-period", "ev-policy-deductible",
             *img, "C-01", "C-05"]
    return Decision(**base, decision="covered", route="automatic", eligible_amount_eur=eligible, citations=cited,
                    confidence=_conf(store, cited), needs_human_review=False,
                    explanation=f"Collision couverte (C-01). Montant eligible : devis de {amount:g} EUR moins "
                                f"franchise de {deductible:g} EUR (C-05) = {eligible:g} EUR.")
