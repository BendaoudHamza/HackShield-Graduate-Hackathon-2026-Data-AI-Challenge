"""Arbitre aveugle : decide a partir de l'EvidenceStore UNIQUEMENT.

Entrees autorisees : EvidenceStore valide, clauses retrouvees dans le contrat,
liste des problemes du pipeline (metadonnees). Ce module n'importe aucune fonction
de lecture de fichier : il ne peut pas consulter les pieces brutes
(verifie par tests/test_blind_arbiter.py).

Chaque affirmation (Reason) cite des evidence_id et/ou des clause_id ; le validateur
rejette toute citation inexistante.
"""

from __future__ import annotations

from .fraud import REVIEW_THRESHOLD
from .models import Decision, ErrorState, Evidence, EvidenceStore, PipelineIssue, Reason, RetrievedClause

DAMAGE_INCIDENTS = {"collision", "glass", "fire", "theft"}
INCIDENT_TO_COVERAGE = {"collision": "collision_damage", "glass": "glass", "theft": "theft", "fire": "fire"}
MIN_AUTO_CONFIDENCE = 0.6


def _one(store: EvidenceStore, kind: str) -> Evidence | None:
    found = store.find(kind)
    return found[0] if found else None


def _unrelated_estimate_prefixes(store: EvidenceStore) -> set[str]:
    itype = _one(store, "incident_type")
    if itype and itype.attributes.get("incident_type") == "mechanical_failure":
        return {e.evidence_id.rsplit("-", 1)[0] for e in store.find("estimate_zone") if e.attributes.get("zones")}
    return set()


def evidence_gaps(store: EvidenceStore) -> list[str]:
    """Pieces exigees par C-03 qui manquent (vide = dossier complet)."""
    itype = _one(store, "incident_type")
    if itype and itype.attributes.get("incident_type") not in DAMAGE_INCIDENTS:
        return []
    gaps = []
    if not _one(store, "description"):
        gaps.append("description de l'incident")
    unrelated = _unrelated_estimate_prefixes(store)
    if not [e for e in store.find("estimate_amount") if e.evidence_id.rsplit("-", 1)[0] not in unrelated]:
        gaps.append("devis ou facture de reparation avec montant")
    if not [e for e in store.find("image_damage") if e.attributes.get("damaged") is True]:
        gaps.append("photo exploitable montrant le dommage")
    return gaps


def _confidence(evs: list[Evidence | None], fraud_score: float) -> float:
    vals = [e.confidence for e in evs if e is not None]
    base = sum(vals) / len(vals) if vals else 0.0
    return round(max(0.0, min(1.0, base * (1 - 0.5 * fraud_score))), 3)


def _ids(*evs: Evidence | None) -> list[str]:
    return [e.evidence_id for e in evs if e is not None]


def decide(store: EvidenceStore, clauses: dict[str, RetrievedClause],
           pipeline_issues: list[PipelineIssue] | None = None) -> Decision:
    issues = list(pipeline_issues or [])
    fraud = store.fraud
    reasons: list[Reason] = []

    itype_ev = _one(store, "incident_type")
    date_ev = _one(store, "incident_date")
    cov_ev = _one(store, "policy_coverage")
    period_ev = _one(store, "policy_period")
    ded_ev = _one(store, "deductible")
    itype = itype_ev.attributes["incident_type"] if itype_ev else None
    coverage = set(cov_ev.attributes["coverage"]) if cov_ev else set()

    def clause(issue: str) -> list[str]:
        c = clauses.get(issue)
        return [c.clause_id] if c else []

    def make(decision, route, explanation, confidence, eligible=None, status="ok") -> Decision:
        cites: list[str] = []
        for r in reasons:
            for c in r.citations:
                if c not in cites:
                    cites.append(c)
        needs_review = route != "automatic"
        if needs_review and not any(i.state == ErrorState.NEEDS_HUMAN_REVIEW for i in issues):
            issues.append(PipelineIssue(state=ErrorState.NEEDS_HUMAN_REVIEW, step="arbiter", message=explanation))
        return Decision(
            claim_id=store.claim_id, decision=decision, route=route,
            fraud_score=fraud.score, fraud_risk=fraud.risk_level, fraud_signals=fraud.signals,
            eligible_amount_eur=eligible, citations=cites, confidence=confidence,
            needs_human_review=needs_review, explanation=explanation, reasons=reasons,
            status=status, errors=issues,
        )

    # 0. dossier inexploitable : formulaire ou police absents
    if not (date_ev and itype_ev) or not cov_ev:
        missing = [n for n, e in (("date du sinistre", date_ev), ("type d'incident", itype_ev),
                                  ("police", cov_ev)) if e is None]
        reasons.append(Reason(text=f"Informations obligatoires manquantes : {', '.join(missing)}.",
                              citations=clause("evidence_requirement") + _ids(date_ev, itype_ev, cov_ev)))
        return make("undetermined", "human_review",
                    f"Dossier incomplet ({', '.join(missing)}) : transmis en revue humaine sans conclusion.",
                    0.0, status="invalid_input")

    # 1. exclusion : panne mecanique sans collision (C-02)
    if itype == "mechanical_failure":
        reasons.append(Reason(text="L'incident declare est une panne mecanique sans collision.",
                              citations=_ids(itype_ev)))
        reasons.append(Reason(text="Une panne mecanique sans collision assuree est exclue de la garantie collision.",
                              citations=clause("exclusion_mechanical") + _ids(cov_ev)))
        if fraud.score >= REVIEW_THRESHOLD:
            reasons.append(Reason(text="Signaux de fraude a verifier malgre l'exclusion.",
                                  citations=clause("fraud_review")))
            return make("not_covered", "fraud_review",
                        "Non couvert (exclusion panne mecanique) ; signaux de fraude a examiner.",
                        _confidence([itype_ev, cov_ev], fraud.score))
        return make("not_covered", "automatic",
                    "Sinistre non couvert : panne mecanique sans collision, exclue de la garantie collision (C-02).",
                    _confidence([itype_ev, cov_ev], fraud.score))

    # 2. sinistre hors periode de validite (C-01)
    if period_ev and period_ev.attributes.get("incident_in_period") is False:
        reasons.append(Reason(text="Le sinistre est survenu hors de la periode de validite de la police.",
                              citations=clause("coverage") + _ids(period_ev, date_ev)))
        return make("not_covered", "automatic",
                    "Sinistre non couvert : date hors de la periode de validite de la police.",
                    _confidence([period_ev, date_ev], fraud.score))

    # 3. garantie non souscrite
    needed = INCIDENT_TO_COVERAGE.get(itype)
    if needed and needed not in coverage:
        cites = clause("coverage") if itype == "collision" else []
        reasons.append(Reason(text=f"La police ne comporte pas la garantie '{needed}' requise pour ce sinistre.",
                              citations=cites + _ids(cov_ev, itype_ev)))
        if not cites:  # aucune clause pour fonder un refus : un humain tranche
            return make("undetermined", "human_review",
                        f"Garantie '{needed}' absente mais aucune clause applicable retrouvee.", 0.4)
        return make("not_covered", "automatic", f"Sinistre non couvert : garantie '{needed}' non souscrite.",
                    _confidence([cov_ev, itype_ev], fraud.score))
    if needed is None:
        reasons.append(Reason(text=f"Type d'incident '{itype}' non pris en charge par les regles automatiques.",
                              citations=_ids(itype_ev)))
        return make("undetermined", "human_review", "Type d'incident non gere automatiquement.", 0.3)

    # 4. contradictions materielles / score de fraude eleve (C-04) -> revue fraude, pas d'accusation
    if fraud.score >= REVIEW_THRESHOLD or store.consistency.status == "inconsistent":
        signal_ids: list[str] = []
        for s in fraud.detailed_signals:
            for i in s.evidence_ids:
                if i not in signal_ids:
                    signal_ids.append(i)
        reasons.append(Reason(text="La couverture collision depend de la coherence du dommage avec l'evenement "
                                   "declare, qui n'est pas etablie.", citations=clause("coverage") + _ids(itype_ev)))
        reasons.append(Reason(text="Contradictions materielles detectees : " + " ; ".join(store.consistency.issues),
                              citations=clause("fraud_review") + signal_ids))
        reasons.append(Reason(text="Ces signaux ne prouvent pas une fraude : ils imposent une verification humaine.",
                              citations=clause("fraud_review")))
        return make("undetermined", "fraud_review",
                    f"Transmis en revue fraude (score {fraud.score:.2f}) : contradictions a verifier. "
                    "Aucune conclusion de fraude n'est tiree automatiquement.",
                    _confidence([itype_ev, date_ev], fraud.score))

    # 5. pieces manquantes ou illisibles (C-03) -> revue humaine
    gaps = evidence_gaps(store)
    if gaps:
        reasons.append(Reason(text=f"Pieces manquantes ou inexploitables : {', '.join(gaps)}.",
                              citations=clause("evidence_requirement") + _ids(itype_ev, _one(store, "description"))))
        reasons.append(Reason(text="Une piece manquante ne prouve pas une fraude ; aucune conclusion n'est inventee.",
                              citations=clause("evidence_requirement")))
        return make("undetermined", "human_review",
                    f"Transmis en revue humaine : {', '.join(gaps)}.", 0.0, status="degraded")

    # 6. dossier couvert : collision dans la periode, preuves coherentes
    damage_imgs = [e for e in store.find("image_damage") if e.attributes.get("damaged") is True]
    estimate = store.find("estimate_amount")[0]
    deductible = ded_ev.attributes["deductible_eur"] if ded_ev else 0.0
    amount = estimate.attributes["amount_eur"]
    eligible = round(max(0.0, amount - deductible), 2)

    period_known = period_ev is not None and period_ev.attributes.get("incident_in_period") is True
    reasons.append(Reason(
        text=f"Collision du {date_ev.attributes['incident_date']}"
             + (" survenue pendant la periode de validite" if period_known else "")
             + ", garantie collision souscrite, dommage visible coherent avec l'evenement declare.",
        citations=clause("coverage") + _ids(date_ev, itype_ev, period_ev, cov_ev) + [e.evidence_id for e in damage_imgs],
    ))
    if not period_known:
        reasons.append(Reason(text="La periode de validite de la police n'est pas renseignee : la condition de "
                                   "date de C-01 ne peut pas etre verifiee automatiquement.",
                              citations=clause("coverage") + _ids(cov_ev)))
    reasons.append(Reason(
        text=f"Montant eligible = devis {amount:g} EUR - franchise {deductible:g} EUR = {eligible:g} EUR.",
        citations=clause("deductible") + _ids(estimate, ded_ev),
    ))
    conf = _confidence([date_ev, itype_ev, estimate, ded_ev] + damage_imgs, fraud.score)
    route = "automatic"
    explanation = (f"Collision couverte. Montant eligible : devis de {amount:g} EUR moins la franchise de "
                   f"{deductible:g} EUR, soit {eligible:g} EUR.")
    not_run = [c for c, st in store.consistency.checks.items() if st == "not_executed"]
    if not period_known:
        route = "human_review"
        explanation += " Periode de validite a confirmer par un gestionnaire."
    if not_run:
        # un controle qui n'a pas pu s'executer est une incertitude, pas un succes (C-01)
        route = "human_review"
        labels = {"estimate_chronology": "chronologie devis/sinistre", "amount_match": "montant declare/devis",
                  "zone_image_estimate": "zone du devis/zone endommagee"}
        reasons.append(Reason(
            text="Controle(s) de coherence non executable(s), donnee non extraite : "
                 + ", ".join(labels.get(c, c) for c in not_run) + ". La coherence du dommage avec l'evenement "
                 "declare ne peut pas etre confirmee automatiquement.",
            citations=clause("coverage") + _ids(estimate)))
        explanation += " Controle(s) non executable(s) : validation humaine requise."
    if route == "automatic" and (store.consistency.status == "ambiguous" or conf < MIN_AUTO_CONFIDENCE
                                 or fraud.risk_level == "medium"):
        route = "human_review"
        reasons.append(Reason(text="Ambiguites ou confiance insuffisante : validation humaine requise. "
                                   + " ; ".join(store.consistency.issues),
                              citations=clause("fraud_review") if store.consistency.issues else _ids(estimate)))
        explanation += " Proposition soumise a validation humaine."
    return make("covered", route, explanation, conf, eligible=eligible)
