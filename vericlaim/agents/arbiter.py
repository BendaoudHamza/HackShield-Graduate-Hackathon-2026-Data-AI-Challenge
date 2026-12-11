"""Arbitre aveugle (F6, regle N2).

Ne recoit QUE l'EvidenceStore valide : jamais les pieces brutes, jamais le dossier
d'origine, jamais les chemins de fichiers. Il ne fait aucune lecture disque.
Rend covered / not_covered / undetermined et la route automatic / human_review /
fraud_review, en citant uniquement des evidence_id presents dans l'EvidenceStore
et des clauses (C-0x) retrouvees par le raisonneur de contrat.

Regles, dans l'ordre (la premiere qui s'applique decide) :
1. preuves de base absentes (type, date, police)      -> undetermined, human_review (C-03)
2. sinistre hors periode de la police                 -> not_covered, automatic (clause de garantie)
3. garantie necessaire absente de la police/exclusion -> not_covered, automatic (clause d'exclusion)
4. risque de fraude eleve OU contradiction materielle -> undetermined, fraud_review (C-04 : "material
   (date / montant / description / devis / document)     contradictions ... require a fraud review")
5. preuves insuffisantes ou ambigues                  -> undetermined, human_review (C-03)
6. risque moyen ou contradiction                      -> undetermined, human_review (C-04)
7. sinon covered : devis - franchise (C-01, C-05). Si confiance < seuil, ambiguite ou periode non
   verifiable : undetermined + human_review, avec le montant indicatif dans l'explication (meme
   convention que le cas CLM-SYN-002 de l'organisateur : revue humaine => pas de conclusion).
"""
from __future__ import annotations

from vericlaim.agents.checks import extract_facts
from vericlaim.agents.fraud_agent import risk_level
from vericlaim.agents.checks import evidence_sufficient
from vericlaim.config import MIN_CONFIDENCE_AUTOMATIC
from vericlaim.schemas import Decision, ErrorState, EvidenceStore

# Contradictions materielles au sens de la clause C-04 (codes produits par agents/checks.py).
MATERIAL_CODES = {"estimate_before_incident", "amount_gap", "severity_mismatch", "suspicious_document_text"}


def _clauses_by_question(store: EvidenceStore) -> dict[str, str]:
    """question ('coverage', 'missing_evidence', ...) -> identifiant de clause retrouve."""
    out: dict[str, str] = {}
    for e in store.evidences:
        cid = e.attributes.get("clause_id") if e.source_type == "contract" else None
        if cid:
            for q in e.attributes.get("answers", []):
                out.setdefault(q, cid)
    return out


def _clause_text(store: EvidenceStore, cid: str) -> str:
    e = next((x for x in store.evidences if x.attributes.get("clause_id") == cid), None)
    return e.claim if e else cid


def decide(store: EvidenceStore, rejected: set[str] | None = None) -> Decision:
    """Decision a partir de l'EvidenceStore seul. `rejected` : citations refusees par le validateur."""
    rejected = rejected or set()
    f = extract_facts(store.evidences)
    ids = store.ids()
    q = _clauses_by_question(store)
    sufficient = evidence_sufficient(store.evidences)
    risk = risk_level(store.fraud.score, sufficient)
    signals = store.fraud.signals

    def conf_of(cites: list[str]) -> float:
        vals = [f.by_id[c].confidence for c in cites if c in f.by_id]
        return round(min(vals), 3) if vals else 0.5

    def make(decision, route, cites, explanation, amount=None, errors=(), confidence=None):
        cites = [c for c in dict.fromkeys(cites) if c and c not in rejected]
        conf = conf_of(cites) if confidence is None else confidence
        review = route != "automatic"
        errs = list(errors) + ([ErrorState.NEEDS_HUMAN_REVIEW] if review else [])
        return Decision(claim_id=store.claim_id, decision=decision, route=route,
                        fraud_score=store.fraud.score, fraud_risk=risk, fraud_signals=signals,
                        eligible_amount_eur=amount, citations=cites, confidence=conf,
                        needs_human_review=review, explanation=explanation,
                        errors=list(dict.fromkeys(errs)))

    # 1. Preuves de base
    base = ["ev-form-incident-type", "ev-form-incident-date", "ev-policy-coverage", "ev-policy-period"]
    missing = [b for b in base if b not in ids]
    if missing:
        return make("undetermined", "human_review", [q.get("missing_evidence")],
                    "Informations de base manquantes (" + ", ".join(missing) + ") : le dossier doit etre "
                    "complete et examine par un gestionnaire.", errors=[ErrorState.INVALID_INPUT],
                    confidence=0.5).model_copy(update={"fraud_risk": "unknown"})

    cov_clause = q.get("coverage")

    # 2. Periode
    if f.incident_in_period is False:
        return make("not_covered", "automatic", ["ev-form-incident-date", "ev-policy-period", cov_clause],
                    f"Le sinistre du {f.incident_date} est en dehors de la periode de validite de la police. "
                    f"{_clause_text(store, cov_clause) if cov_clause else ''}".strip())

    # 3. Garantie / exclusion
    req = f.required_coverage
    if not req or req not in f.policy_coverage:
        why = (f"Un sinistre de type '{f.incident_type}' ne releve d'aucune garantie dommages"
               if not req else f"La garantie '{req}' n'est pas souscrite (garanties : {', '.join(f.policy_coverage)})")
        return make("not_covered", "automatic", ["ev-form-incident-type", "ev-policy-coverage", cov_clause],
                    f"{why}. {_clause_text(store, cov_clause) if cov_clause else ''}".strip())

    # 4. Fraude elevee ou contradiction materielle (C-04) : jamais d'accusation, revue specialisee
    material = [i.split(":")[0] for i in store.consistency.issues if i.split(":")[0] in MATERIAL_CODES]
    if risk == "high" or material:
        sig_ids = [i for s in signals for i in s.split("[")[-1].rstrip("]").split(", ") if i.startswith("ev-")]
        codes = ", ".join(s.split(":")[0] for s in signals)
        return make("undetermined", "fraud_review", sig_ids + [cov_clause, q.get("fraud_review")],
                    f"Signaux de fraude detectes ({codes}). Score de fraude {store.fraud.score:.2f} "
                    "au-dessus du seuil de revue. Un signal de fraude n'est pas une preuve de fraude : "
                    "le dossier est transmis a une revue fraude humaine sans conclusion automatique.")

    # 5. Preuves insuffisantes
    if not sufficient or f.attachment_issues:
        need = []
        if not f.relevant_estimates:
            need.append("devis de reparation")
        if not f.images:
            need.append("image du dommage")
        need += f.attachment_issues
        cites = ["ev-form-attachments", q.get("missing_evidence")]
        cites += [e.evidence_id for e in f.images]
        return make("undetermined", "human_review", cites,
                    "Preuves insuffisantes pour decider (" + ", ".join(need or ["pieces"]) + "). Une piece "
                    "manquante ne prouve pas une fraude : revue humaine pour completer le dossier.",
                    confidence=0.5)

    # 6. Risque moyen ou incoherence
    if risk == "medium" or store.consistency.status == "inconsistent":
        return make("undetermined", "human_review", [cov_clause, q.get("fraud_review")],
                    f"Incoherences a verifier ({'; '.join(store.consistency.issues) or 'risque moyen'}). "
                    "Revue humaine.", confidence=0.6)

    # 7. Couvert
    est = max(f.relevant_estimates, key=lambda e: e.amount.confidence)
    repair = float(est.amount.attributes["amount_eur"])
    ded_ev = f.by_id.get("ev-policy-deductible")
    deductible = float(ded_ev.attributes.get("deductible_eur", 0)) if ded_ev else 0.0
    amount = max(0.0, repair - deductible)
    cites = ["ev-form-incident-date", "ev-form-incident-type", "ev-policy-coverage", "ev-policy-period",
             est.amount.evidence_id, f.damage_images[0].evidence_id if f.damage_images else None,
             "ev-policy-deductible", cov_clause, q.get("deductible")]
    decision = make("covered", "automatic", cites,
                    f"{f.incident_type.capitalize()} couverte par la garantie '{req}'. Le montant eligible est le "
                    f"devis de {repair:.0f} EUR moins la franchise de {deductible:.0f} EUR, soit {amount:.0f} EUR.",
                    amount=amount)
    if f.incident_in_period is None:
        decision.explanation += " Les dates de validite de la police ne sont pas fournies : periode a verifier."
    if (decision.confidence < MIN_CONFIDENCE_AUTOMATIC or store.consistency.status == "ambiguous"
            or f.incident_in_period is None):
        why = "; ".join(i.split(" [")[0] for i in store.consistency.issues) or "confiance insuffisante"
        decision = decision.model_copy(update={
            "decision": "undetermined", "route": "human_review", "needs_human_review": True,
            "eligible_amount_eur": None,
            "errors": list(dict.fromkeys(decision.errors + [ErrorState.NEEDS_HUMAN_REVIEW])),
            "explanation": decision.explanation.replace("couverte par la garantie", "relevant de la garantie")
                           .replace("Le montant eligible est", "Le montant indicatif serait")
                           + f" A verifier par un gestionnaire avant toute conclusion ({why})."})
    return decision
